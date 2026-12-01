import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { apiGet, originalUrl } from "../lib/api.js";
import { COURSE_LABEL, formatDateTime } from "../lib/format.js";
import { displayName, useSession } from "../lib/session.jsx";

function DownloadIcon() {
  return (
    <svg width="14" height="14" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2} aria-hidden="true">
      <path strokeLinecap="round" strokeLinejoin="round" d="M4 16v2a2 2 0 002 2h12a2 2 0 002-2v-2M12 4v12M8 12l4 4 4-4" />
    </svg>
  );
}

// How each event type is named and coloured.
const EVENT = {
  uploaded: ["Uploaded", "text-gray-700"],
  convert_succeeded: ["Converted", "text-gray-600"],
  extract_succeeded: ["Figures & equations extracted", "text-gray-600"],
  process_succeeded: ["AI draft finished", "text-gray-600"],
  convert_failed: ["Conversion failed", "text-red-700"],
  extract_failed: ["Extraction failed", "text-red-700"],
  process_failed: ["AI processing failed", "text-red-700"],
  ai_draft: ["AI draft", "text-purple-700"],
  edited: ["Edited", "text-blue-700"],
  edit: ["Edited", "text-blue-700"],
  approve: ["Approved", "text-green-700"],
  flag: ["Flagged", "text-red-700"],
  unflag: ["Unflagged", "text-gray-700"],
  send_back: ["Sent back", "text-orange-700"],
  regenerate: ["Regenerate requested", "text-purple-700"],
};
const ROLE = { professor: "Professor", ta: "Teaching assistant" };

function actorLine(e) {
  if (e.actor_type === "ai") return ["AccessPath AI", "AI draft generator"];
  if (e.actor_type === "system") return ["AccessPath", "Processing pipeline"];
  return [displayName(e.actor), ROLE[e.role] || ""];
}

function toCsv(rows) {
  const cell = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const header = ["time", "event", "actor", "role", "version", "details"];
  return [header, ...rows].map((r) => r.map(cell).join(",")).join("\n");
}

export default function AuditLog() {
  const { id } = useParams();
  const { classes } = useSession();
  const [doc, setDoc] = useState(null);
  const [events, setEvents] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    let cancelled = false;
    Promise.all([apiGet(`/documents/${id}`), apiGet(`/documents/${id}/audit`)])
      .then(([d, a]) => { if (!cancelled) { setDoc(d); setEvents(a); } })
      .catch((err) => { if (!cancelled) setError(err.status === 404 ? "This document doesn't exist or isn't in your courses." : err.message); });
    return () => { cancelled = true; };
  }, [id]);

  if (error) return <div className="p-8" role="alert"><p className="text-sm text-red-700">{error}</p></div>;
  if (!events) return <div className="p-8 text-sm text-gray-500" role="status">Loading audit log…</div>;

  const course = classes.find((c) => c.id === doc.class_id);

  const exportCsv = () => {
    const rows = events.map((e) => {
      const [who, role] = actorLine(e);
      return [e.at, (EVENT[e.type] || [e.type])[0], who, role, e.version ?? "", e.detail];
    });
    const blob = new Blob([toCsv(rows)], { type: "text/csv" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `audit-${doc.filename.replace(/\.[^.]+$/, "")}.csv`;
    a.click();
    URL.revokeObjectURL(a.href);
  };

  return (
    <div className="p-8">
      <div className="text-sm text-blue-700 font-medium mb-2">{COURSE_LABEL(course)}</div>

      <div className="flex items-start justify-between mb-6">
        <div>
          <h1 className="text-3xl font-bold text-gray-900">Document audit log</h1>
          <p className="text-sm text-gray-500 mt-1">
            <Link to={`/document/${doc.id}`} className="hover:underline">{doc.filename}</Link> · {doc.lecture.title}
          </p>
        </div>
        <button onClick={exportCsv} className="flex items-center gap-2 rounded-lg border border-gray-300 px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 transition-colors">
          <DownloadIcon /> Export audit log
        </button>
      </div>

      <div className="rounded-xl border border-gray-200 overflow-hidden">
        <table className="w-full text-sm">
          <thead>
            <tr className="bg-gray-50 border-b border-gray-200">
              <th className="text-left px-5 py-3 font-semibold text-gray-600">Time / event</th>
              <th className="text-left px-4 py-3 font-semibold text-gray-600">Actor / responsibility</th>
              <th className="text-left px-4 py-3 font-semibold text-gray-600">Version</th>
              <th className="text-left px-4 py-3 font-semibold text-gray-600">Details</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-gray-100">
            {events.map((e, i) => {
              const [label, color] = EVENT[e.type] || [e.type, "text-gray-600"];
              const [who, role] = actorLine(e);
              return (
                <tr key={i} className="hover:bg-gray-50 transition-colors">
                  <td className="px-5 py-4 align-top">
                    <div className="font-medium text-gray-700 text-xs">{formatDateTime(e.at)}</div>
                    <div className={`text-xs font-semibold mt-0.5 ${color}`}>{label}</div>
                  </td>
                  <td className="px-4 py-4 align-top">
                    <div className="font-medium text-gray-800 text-xs">{who}</div>
                    <div className="text-xs text-gray-500">{role}</div>
                  </td>
                  <td className="px-4 py-4 align-top">
                    <span className="rounded bg-gray-100 px-2 py-0.5 text-xs font-medium text-gray-700">
                      {e.version ? `v${e.version}` : "Source"}
                    </span>
                  </td>
                  <td className="px-4 py-4 align-top text-xs text-gray-700 max-w-md">{e.detail}</td>
                </tr>
              );
            })}
          </tbody>
        </table>

        <div className="flex items-center justify-between px-5 py-4 bg-gray-50 border-t border-gray-200">
          <span className="text-xs text-gray-500">{events.length} events, newest first.</span>
          <div className="flex gap-3">
            <Link to={`/review/${doc.id}`} className="rounded-lg border border-gray-300 px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 transition-colors">
              Review pieces
            </Link>
            <a href={originalUrl(doc.id)} target="_blank" rel="noreferrer" className="rounded-lg border border-gray-300 px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 transition-colors">
              View original
            </a>
          </div>
        </div>
      </div>
    </div>
  );
}
