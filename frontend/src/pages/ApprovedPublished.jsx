import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { API_BASE, apiGet, apiPost, originalUrl } from "../lib/api.js";
import { COURSE_LABEL, fileTypeLabel, formatDateTime, formatSize } from "../lib/format.js";
import { displayName, useSession } from "../lib/session.jsx";

function DownloadIcon() {
  return (
    <svg width="14" height="14" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M4 16v2a2 2 0 002 2h12a2 2 0 002-2v-2M12 4v12M8 12l4 4 4-4" />
    </svg>
  );
}
function FileIcon() {
  return (
    <svg width="28" height="28" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5} className="text-gray-400">
      <path strokeLinecap="round" strokeLinejoin="round" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
    </svg>
  );
}

const ROLE = { professor: "Professor", ta: "Teaching assistant" };

export default function ApprovedPublished() {
  const { id } = useParams();
  const { classes, roleIn } = useSession();
  const [doc, setDoc] = useState(null);
  const [exports, setExports] = useState([]);
  const [events, setEvents] = useState([]);
  const [error, setError] = useState(null);
  const [buildError, setBuildError] = useState(null);
  const [building, setBuilding] = useState(false);

  const load = useCallback(async () => {
    const d = await apiGet(`/documents/${id}`);
    const [ex, a] = await Promise.all([
      apiGet(`/classes/${d.class_id}/lectures/${d.lecture.id}/exports?document=${id}`),
      apiGet(`/documents/${id}/audit`),
    ]);
    setDoc(d);
    setExports(ex);
    setEvents(a);
    return ex;
  }, [id]);

  useEffect(() => {
    let cancelled = false;
    let timer;
    const tick = () =>
      load()
        .then((ex) => { if (!cancelled && ex.some((e) => e.status === "queued")) timer = setTimeout(tick, 2000); })
        .catch((err) => { if (!cancelled) setError(err.status === 404 ? "This document doesn't exist or isn't in your courses." : err.message); });
    tick();
    return () => { cancelled = true; clearTimeout(timer); };
  }, [load]);

  const build = async () => {
    setBuilding(true);
    setBuildError(null);
    try {
      await apiPost(`/classes/${doc.class_id}/lectures/${doc.lecture.id}/exports`, { document_id: doc.id });
      const poll = async () => {
        const ex = await load();
        if (ex.some((e) => e.status === "queued")) setTimeout(poll, 2000);
        else setBuilding(false);
      };
      poll();
    } catch (err) {
      setBuildError(err.message);
      setBuilding(false);
    }
  };

  if (error) return <div className="p-8" role="alert"><p className="text-sm text-red-700">{error}</p></div>;
  if (!doc) return <div className="p-8 text-sm text-gray-500" role="status">Loading…</div>;

  const course = classes.find((c) => c.id === doc.class_id);
  const r = doc.review;
  const allApproved = r.total > 0 && r.approved + r.exported === r.total;
  const latest = exports[0];
  const latestDone = exports.find((e) => e.status === "done");
  const fileUrl = (e, download) => `${API_BASE}/classes/${doc.class_id}/exports/${e.id}/file${download ? "?download=1" : ""}`;
  const signoffs = events.filter((e) => e.type === "approve" || e.type === "edited" || e.type === "edit").slice(0, 4);
  const isProf = roleIn(doc.class_id) === "professor";

  return (
    <div className="p-8">
      <div className="text-sm text-blue-700 font-medium mb-2">{COURSE_LABEL(course)}</div>

      <div className="flex items-start justify-between mb-6">
        <div>
          <h1 className="text-3xl font-bold text-gray-900">{latestDone ? "Approved & published" : "Publish accessible version"}</h1>
          <p className="text-sm text-gray-500 mt-1">
            {doc.lecture.title} · publishing builds one accessible HTML page from this file once all its pieces are approved.
          </p>
        </div>
        <span className={`flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold ${latestDone ? "border-blue-300 bg-blue-50 text-blue-800" : "border-gray-300 bg-gray-50 text-gray-700"}`}>
          {latestDone ? `Published ${formatDateTime(latestDone.updated_at)}` : allApproved ? "Ready to publish" : `${r.approved + r.exported} of ${r.total} pieces approved`}
        </span>
      </div>

      <div className="grid grid-cols-3 gap-5">
        <div className="col-span-2 flex flex-col gap-5">
          <div className="rounded-xl border border-gray-200 bg-white p-6">
            <h2 className="text-lg font-semibold text-gray-900 mb-4">Original file</h2>
            <div className="flex items-start gap-3 mb-4">
              <FileIcon />
              <div>
                <div className="font-semibold text-gray-900">{doc.filename}</div>
                <div className="text-xs text-gray-500 mt-0.5">Uploaded by {displayName(doc.uploaded_by)} · {formatDateTime(doc.created_at)}</div>
                <div className="text-xs text-gray-500">{fileTypeLabel(doc.filename)} · {formatSize(doc.size_bytes)}</div>
              </div>
            </div>
            <div className="flex gap-3">
              <a href={originalUrl(doc.id)} target="_blank" rel="noreferrer" className="rounded-lg border border-gray-300 px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 transition-colors">View original</a>
              <a href={originalUrl(doc.id, { download: true })} className="flex items-center gap-1.5 rounded-lg border border-gray-300 px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 transition-colors">
                <DownloadIcon /> Download {fileTypeLabel(doc.filename)}
              </a>
            </div>
          </div>

          <div className="rounded-xl border border-gray-200 bg-white p-6">
            <h2 className="text-lg font-semibold text-gray-900 mb-4">Accessible HTML</h2>

            {latestDone ? (
              <iframe title={`Accessible version of ${doc.lecture.title}`} src={fileUrl(latestDone)} sandbox=""
                className="h-96 w-full rounded-lg border border-gray-200 mb-5 bg-white" />
            ) : (
              <div className="rounded-lg border border-gray-200 bg-gray-50 p-6 mb-5 min-h-32 flex items-center justify-center text-sm text-gray-500 text-center">
                {latest?.status === "queued" || building ? "Building the accessible page…" : allApproved ? "Not built yet." : "Approve every piece in this lecture before publishing."}
              </div>
            )}

            {latest?.status === "failed" && <p role="alert" className="mb-3 text-sm text-red-600">The last build failed: {latest.error}</p>}
            {buildError && <p role="alert" className="mb-3 text-sm text-red-600">{buildError}</p>}

            <div className="flex items-center gap-3">
              {latestDone && (
                <>
                  <a href={fileUrl(latestDone)} target="_blank" rel="noreferrer" className="rounded-lg bg-blue-900 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 transition-colors">Open accessible version</a>
                  <a href={fileUrl(latestDone, true)} className="flex items-center gap-1.5 rounded-lg border border-gray-300 px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 transition-colors">
                    <DownloadIcon /> Download HTML
                  </a>
                </>
              )}
              {isProf && (
                <button onClick={build} disabled={building || latest?.status === "queued" || !allApproved}
                  title={!allApproved ? "Every piece must be approved first" : undefined}
                  className="rounded-lg border border-gray-300 px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 disabled:opacity-50">
                  {building || latest?.status === "queued" ? "Building…" : latestDone ? "Rebuild" : "Build accessible HTML"}
                </button>
              )}
              {!allApproved && <Link to={`/review/${doc.id}`} className="text-sm font-semibold text-blue-700 hover:underline">Go to review →</Link>}
            </div>
            {!isProf && <p className="mt-3 text-xs text-gray-500">Only a professor can publish.</p>}
          </div>
        </div>

        <div className="flex flex-col gap-5">
          <div className="rounded-xl border border-gray-200 bg-white p-5">
            <h3 className="font-semibold text-gray-900 mb-3">Human signoff</h3>
            {signoffs.length === 0 && <p className="text-xs text-gray-500">No approvals or edits yet.</p>}
            {signoffs.map((e, i) => (
              <div key={i} className="mb-3 pb-3 border-b border-gray-100 last:border-0 last:mb-0 last:pb-0">
                <div className="font-semibold text-gray-800 text-sm">{displayName(e.actor)}</div>
                <div className="text-xs text-gray-500">{e.type === "approve" ? "Approved" : "Edited"}{e.role ? ` · ${ROLE[e.role]}` : ""}</div>
                <div className="text-xs text-gray-400 mt-1">{formatDateTime(e.at)}</div>
              </div>
            ))}
          </div>

          <div className="rounded-xl border border-gray-200 bg-white p-5">
            <h3 className="font-semibold text-gray-900 mb-3">Builds</h3>
            {exports.length === 0 && <p className="text-xs text-gray-500">None yet.</p>}
            {exports.slice(0, 5).map((e) => (
              <div key={e.id} className="text-xs text-gray-600 mb-1">
                {formatDateTime(e.created_at)} · {e.status} · {e.created_by_email}
              </div>
            ))}
            <Link to={`/audit/${doc.id}`} className="mt-2 inline-block text-xs text-blue-700 hover:underline">View audit history →</Link>
          </div>
        </div>
      </div>
    </div>
  );
}
