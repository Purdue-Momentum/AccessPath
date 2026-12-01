import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { apiGet } from "../lib/api.js";
import { fileTypeLabel, formatDateTime } from "../lib/format.js";
import { displayName, useSession } from "../lib/session.jsx";

// File-type chip (PDF / VID / etc.) shown at the left of each card.
function FileChip({ type }) {
  return (
    <div className="flex h-11 w-11 items-center justify-center rounded-lg bg-blue-50 text-xs font-bold text-blue-700 flex-shrink-0">
      {type}
    </div>
  );
}

function InfoIcon() {
  return (
    <svg width="16" height="16" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2} className="text-blue-600 flex-shrink-0">
      <path strokeLinecap="round" strokeLinejoin="round" d="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
    </svg>
  );
}

function StatusBadge({ status }) {
  if (status === "awaiting_review")
    return <span className="rounded-full bg-yellow-100 px-2.5 py-0.5 text-xs font-medium text-yellow-800">Awaiting review</span>;
  if (status === "flagged")
    return <span className="rounded-full bg-red-100 px-2.5 py-0.5 text-xs font-medium text-red-800">Flagged</span>;
  return null;
}

export default function HumanReviewQueue() {
  const navigate = useNavigate();
  const { classes } = useSession();
  const [docs, setDocs] = useState(null);
  const [error, setError] = useState(null);
  const [courseFilter, setCourseFilter] = useState("all");

  useEffect(() => {
    let cancelled = false;
    // For each course: what's waiting for me (TA or professor queue), what's flagged,
    // and the document list for names. Then group the pieces by document.
    Promise.all(classes.map(async (c) => {
      const [queue, flagged, documents] = await Promise.all([
        apiGet(`/classes/${c.id}/queue`),
        apiGet(`/classes/${c.id}/nodes?state=flagged`),
        apiGet(`/classes/${c.id}/documents`),
      ]);
      const byId = Object.fromEntries(documents.map((d) => [d.id, d]));
      const groups = {};
      for (const [n, kind] of [...queue.map((n) => [n, "waiting"]), ...flagged.map((n) => [n, "flagged"])]) {
        const doc = byId[n.source_file];
        if (!doc) continue;
        groups[doc.id] ??= { doc, course: c, waiting: 0, flagged: 0, lowest: 1 };
        groups[doc.id][kind] += 1;
        if (n.confidence != null) groups[doc.id].lowest = Math.min(groups[doc.id].lowest, n.confidence);
      }
      return Object.values(groups);
    }))
      .then((all) => {
        if (cancelled) return;
        // Flagged first, then least confident AI output first.
        setDocs(all.flat().sort((a, b) => (b.flagged - a.flagged) || (a.lowest - b.lowest)));
      })
      .catch((err) => { if (!cancelled) setError(err.message); });
    return () => { cancelled = true; };
  }, [classes]);

  const shown = (docs || []).filter((g) => courseFilter === "all" || g.course.id === courseFilter);
  const waitingCount = shown.reduce((n, g) => n + g.waiting, 0);
  const flaggedCount = shown.reduce((n, g) => n + g.flagged, 0);

  const buttonStyle = (index) => {
    const base = "rounded-lg px-5 py-2.5 text-sm font-semibold transition-colors whitespace-nowrap";
    return index === 0
      ? `${base} bg-blue-900 text-white hover:bg-blue-800`
      : `${base} border border-gray-300 text-gray-700 hover:bg-gray-50`;
  };

  return (
    <div className="p-8">
      <h1 className="text-3xl font-bold text-gray-900 mb-1">Human review queue</h1>
      <p className="text-sm text-gray-500 mb-4">
        Documents with pieces waiting for you, or flagged. Least confident AI output comes first.
      </p>

      <div className="flex items-center gap-3 mb-4">
        <span className="rounded-full bg-blue-100 px-3 py-1 text-xs font-semibold text-blue-800">
          {shown.length} document{shown.length === 1 ? "" : "s"} to review
        </span>
        <span className="text-xs font-medium text-gray-600">{waitingCount} pieces waiting for you</span>
        <span className="text-xs font-medium text-gray-600">{flaggedCount} flagged</span>
      </div>

      {classes.length > 1 && (
        <div className="flex items-center gap-2 mb-6">
          <select aria-label="Filter by course" value={courseFilter} onChange={(e) => setCourseFilter(e.target.value)}
            className="rounded-lg border border-gray-300 bg-white px-3 py-1.5 text-xs font-medium text-gray-700">
            <option value="all">Course: All courses</option>
            {classes.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        </div>
      )}

      {error && <div role="alert" className="mb-4 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>}

      <div className="flex flex-col gap-3 mb-6">
        {docs === null && !error && <p className="text-sm text-gray-500" role="status">Loading queue…</p>}
        {docs !== null && shown.length === 0 && (
          <div className="rounded-xl border border-gray-200 bg-white p-6 text-sm text-gray-600">Nothing is waiting for you. Nice work.</div>
        )}
        {shown.map((g, index) => (
          <div key={g.doc.id} className="flex items-center gap-4 rounded-xl border border-gray-200 bg-white p-5 hover:border-gray-300 transition-colors">
            <FileChip type={fileTypeLabel(g.doc.filename)} />
            <div className="flex-1 min-w-0">
              <div className="font-semibold text-gray-900">{g.doc.filename}</div>
              <div className="text-xs text-gray-500 mt-0.5">
                {g.course.name} · {g.doc.lecture.title} · uploaded by {displayName(g.doc.uploaded_by)} · {formatDateTime(g.doc.created_at)}
              </div>
              <div className="text-sm text-gray-600 mt-1">
                {g.waiting} piece{g.waiting === 1 ? "" : "s"} waiting for you
                {g.flagged ? ` · ${g.flagged} flagged` : ""}
                {g.lowest < 1 ? ` · lowest AI confidence ${Math.round(g.lowest * 100)}%` : ""}
              </div>
            </div>
            <div className="flex flex-col items-end gap-1 min-w-max">
              <StatusBadge status={g.flagged ? "flagged" : "awaiting_review"} />
            </div>
            <button onClick={() => navigate(`/review/${g.doc.id}`)} className={buttonStyle(index)}>
              Review document
            </button>
          </div>
        ))}
      </div>

      <div className="rounded-xl border border-blue-200 bg-blue-50 p-4 mb-4">
        <div className="flex items-center gap-2 font-semibold text-blue-800 text-sm mb-1">
          <InfoIcon />
          Review the whole document before publishing
        </div>
        <p className="text-xs text-gray-600">
          TAs approve each piece first. Only a professor can give final approval and publish.
        </p>
      </div>

      <div className="flex items-center justify-end text-xs text-gray-400">
        <button onClick={() => navigate("/documents")} className="text-blue-700 hover:underline">
          View course documents →
        </button>
      </div>
    </div>
  );
}
