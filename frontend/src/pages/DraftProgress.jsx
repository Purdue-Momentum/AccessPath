import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { apiGet, originalUrl } from "../lib/api.js";
import { COURSE_LABEL, fileTypeLabel, formatDateTime, formatSize, formatTime } from "../lib/format.js";
import { displayName, useSession } from "../lib/session.jsx";

function CheckIcon({ done, failed }) {
  if (failed)
    return (
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2.5} className="text-red-600 flex-shrink-0" aria-hidden="true">
        <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
      </svg>
    );
  if (done)
    return (
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2.5} className="text-blue-700 flex-shrink-0">
        <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
      </svg>
    );
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} className="text-gray-400 flex-shrink-0">
      <circle cx="12" cy="12" r="9" />
    </svg>
  );
}

function SpinnerIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} className="text-blue-600 animate-spin flex-shrink-0">
      <path strokeLinecap="round" d="M12 3a9 9 0 110 18" />
    </svg>
  );
}

function ShieldIcon() {
  return (
    <svg width="28" height="28" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5} className="text-blue-700">
      <path strokeLinecap="round" strokeLinejoin="round" d="M9 12.75L11.25 15 15 9.75m-3-7.036A11.959 11.959 0 013.598 6 11.99 11.99 0 003 9.749c0 5.592 3.824 10.29 9 11.623 5.176-1.332 9-6.03 9-11.622 0-1.31-.21-2.571-.598-3.751h-.152c-3.196 0-6.1-1.248-8.25-3.285z" />
    </svg>
  );
}

// Pipeline stages in order; labels shown to the user.
const STAGES = [
  { stage: "convert", label: "Original saved & text extracted" },
  { stage: "extract", label: "Figures & equations found" },
  { stage: "process", label: "AI draft of accessible text, equations & descriptions" },
];

// Plain-language reasons for a failed draft. The file itself is only the problem
// when the convert or extract stage failed; an AI-stage failure is not about the file type.
const AI_ERRORS = {
  missing_genai_api_key: "The AI isn't set up: add the Purdue GenAI key to backend/.env and restart the backend.",
  incomplete_generation: "The AI's reply was cut off before it finished this file.",
  invalid_document_contract: "The AI returned content in a shape AccessPath couldn't use.",
  invalid_structured_output: "The AI returned content in a shape AccessPath couldn't use.",
  attempts_exhausted: "The AI service didn't respond after several tries.",
};

function failureExplanation(status) {
  const failedStage = status.jobs.find((j) => j.status === "failed")?.stage;
  const code = (status.error || "").trim();
  if (failedStage === "convert" || failedStage === "extract") {
    return {
      title: "We couldn't read this file.",
      advice: "Check that it opens on your computer and is a PDF, Word (.docx), PowerPoint (.pptx) or image, then try again.",
    };
  }
  return {
    title: AI_ERRORS[code] || "The AI couldn't finish drafting this file.",
    advice: "Your file is fine and was saved. This is usually temporary.",
  };
}

const STATUS_WORD = { queued: "Waiting", running: "In progress", succeeded: "Done", failed: "Failed" };

// "about 2 min left" from the backend's rough estimate (PIPELINE_REWORK.md P1).
function timeLeft(seconds) {
  if (seconds == null) return "working out time left…";
  if (seconds < 45) return "less than a minute left";
  const minutes = Math.round(seconds / 60);
  return `about ${minutes} min left`;
}

// What the AI is working through: pages of a PDF (or a PowerPoint converted to one), parts otherwise.
function aiProgressLine(ai, doc) {
  if (!ai) return null;
  const unit = doc?.detected_type === "application/pdf" ? "page" : "part";
  if (ai.done === 0) return `Starting on ${ai.total} ${unit}${ai.total === 1 ? "" : "s"}…`;
  // Pages run in parallel and finish out of order, so this is a count, not "page 4".
  return `${ai.done} of ${ai.total} ${unit}s done · ${timeLeft(ai.seconds_left)}`;
}

export default function DraftProgress() {
  const { id } = useParams();
  const { classes } = useSession();
  const [doc, setDoc] = useState(null);
  const [status, setStatus] = useState(null);
  const [events, setEvents] = useState([]);
  const [error, setError] = useState(null);

  useEffect(() => {
    let cancelled = false;
    let timer;
    apiGet(`/documents/${id}`).then((d) => { if (!cancelled) setDoc(d); }).catch(() => {});
    const poll = async () => {
      try {
        const [s, a] = await Promise.all([apiGet(`/documents/${id}/status`), apiGet(`/documents/${id}/audit`)]);
        if (cancelled) return;
        setStatus(s);
        setEvents(a);
        setError(null);
        if (!s.done) timer = setTimeout(poll, 2000);
        // The piece count only exists once the AI finishes, so load the document again then.
        else apiGet(`/documents/${id}`).then((d) => { if (!cancelled) setDoc(d); }).catch(() => {});
      } catch (err) {
        if (cancelled) return;
        setError(err.status === 404 ? "This document doesn't exist or isn't in your courses." : err.message);
        if (err.status !== 404) timer = setTimeout(poll, 5000);
      }
    };
    poll();
    return () => { cancelled = true; clearTimeout(timer); };
  }, [id]);

  if (error && !status) return <div className="p-8" role="alert"><p className="text-sm text-red-700">{error}</p></div>;
  if (!status) return <div className="p-8 text-sm text-gray-500" role="status">Loading progress…</div>;

  const course = doc ? classes.find((c) => c.id === doc.class_id) : null;
  const byStage = Object.fromEntries(status.jobs.map((j) => [j.stage, j]));
  const failed = status.pipeline_status === "failed" || status.pipeline_status === "rejected";
  const ready = status.pipeline_status === "ready";
  const badge = failed
    ? { text: "Failed", cls: "bg-red-100 text-red-800" }
    : ready
      ? { text: "Draft ready for human review", cls: "bg-green-100 text-green-800" }
      : { text: "Working", cls: "bg-blue-100 text-blue-800" };

  return (
    <div className="p-8">
      {/* Breadcrumb */}
      <div className="text-sm text-blue-700 font-medium mb-2">{COURSE_LABEL(course)}</div>

      <h1 className="text-3xl font-bold text-gray-900 mb-1">
        {ready ? "Your accessible draft is ready" : failed ? "We couldn't create the draft" : "Creating your accessible draft"}
      </h1>
      <p className="text-sm text-gray-500 mb-6">
        {doc?.filename}{doc ? ` · Started by ${displayName(doc.uploaded_by)} at ${formatDateTime(doc.created_at)}` : ""}
      </p>

      <div className="grid grid-cols-3 gap-5">
        {/* Main progress column */}
        <div className="col-span-2 flex flex-col gap-5">
          <div className="rounded-xl border border-gray-200 bg-white p-6">
            <div className="flex items-center justify-between mb-3">
              <span className={`rounded-full text-xs font-semibold px-3 py-1 ${badge.cls}`} role="status">{badge.text}</span>
              <span className="text-2xl font-bold text-blue-800">{status.progress}%</span>
            </div>

            <div className="h-2 bg-gray-200 rounded-full mb-4 overflow-hidden" role="progressbar"
              aria-valuenow={status.progress} aria-valuemin={0} aria-valuemax={100} aria-label="Draft progress">
              <div className={`h-full rounded-full transition-all ${failed ? "bg-red-500" : "bg-blue-700"}`} style={{ width: `${status.progress}%` }} />
            </div>

            <div className="flex flex-col gap-3 mt-5">
              {STAGES.map(({ stage, label }) => {
                const job = byStage[stage];
                const st = job?.status || "queued";
                return (
                  <div key={stage} className="flex items-start gap-3">
                    {st === "running" ? <SpinnerIcon /> : <CheckIcon done={st === "succeeded"} failed={st === "failed"} />}
                    <div>
                      <div className={`text-sm font-semibold ${st === "succeeded" ? "text-gray-700" : st === "running" ? "text-blue-800" : st === "failed" ? "text-red-700" : "text-gray-400"}`}>
                        {label}
                      </div>
                      <div className="text-xs text-gray-500">
                        {stage === "process" && st === "running" && status.ai
                          ? aiProgressLine(status.ai, doc)
                          : STATUS_WORD[st]}
                        {job?.finished_at ? ` · ${formatTime(job.finished_at)}` : ""}
                        {job?.error ? ` · ${job.error}` : ""}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {ready && (
            <div className="rounded-xl border border-green-200 bg-green-50 p-6 flex items-center justify-between">
              <div>
                <h2 className="font-semibold text-gray-900">Ready for human review</h2>
                <p className="text-xs text-gray-600 mt-0.5">
                  {doc?.review?.total ?? "The"} piece{doc?.review?.total === 1 ? "" : "s"} drafted. A TA reviews each one, then a professor approves.
                </p>
              </div>
              <Link to={`/review/${id}`} className="rounded-lg bg-blue-900 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 transition-colors">
                Review draft
              </Link>
            </div>
          )}
          {failed && (
            <div className="rounded-xl border border-red-200 bg-red-50 p-6" role="alert">
              <h2 className="font-semibold text-gray-900">What went wrong</h2>
              <p className="text-sm text-red-700 mt-1">{failureExplanation(status).title}</p>
              <p className="text-xs text-gray-600 mt-3">
                {failureExplanation(status).advice}{" "}
                <Link to="/upload" className="font-semibold text-blue-700 hover:underline">Upload it again</Link>
              </p>
              {status.error && <p className="mt-2 text-xs text-gray-400">Technical detail: {status.error.split("\n")[0]}</p>}
            </div>
          )}
        </div>

        {/* Right sidebar */}
        <div className="flex flex-col gap-5">
          <div className="rounded-xl border border-gray-200 bg-white p-5">
            <h3 className="font-semibold text-gray-900 mb-2">{doc?.lecture?.title}</h3>
            <p className="text-xs text-gray-500 mb-4">
              {doc ? `${doc.filename} · ${fileTypeLabel(doc.filename)} · ${formatSize(doc.size_bytes)}` : ""}
            </p>
            <div className="flex items-start gap-2 mb-2">
              <ShieldIcon />
              <div>
                <div className="text-sm font-semibold text-gray-800 leading-tight">Original safely retained</div>
                <p className="text-xs text-gray-500 mt-1">
                  Conversion never overwrites your source. You can leave this page and return from course documents.
                </p>
              </div>
            </div>
            <a href={originalUrl(id)} target="_blank" rel="noreferrer" className="text-xs text-blue-700 hover:underline mt-2 inline-block">View original →</a>
          </div>

          <div className="rounded-xl border border-gray-200 bg-white p-5">
            <h3 className="font-semibold text-gray-900 mb-3">Live activity</h3>
            <div className="flex flex-col gap-3" aria-live="polite">
              {events.slice(0, 8).map((item, i) => (
                <div key={i}>
                  <div className="text-xs font-semibold text-blue-700">{formatTime(item.at)}</div>
                  <div className="text-xs text-gray-600">{item.detail}</div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
