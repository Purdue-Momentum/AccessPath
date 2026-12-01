import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { apiGet, originalUrl } from "../lib/api.js";
import { COURSE_LABEL, documentStatus, fileTypeLabel, formatDateTime, formatSize } from "../lib/format.js";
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
    <svg width="20" height="20" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
    </svg>
  );
}
function HtmlIcon() {
  return (
    <svg width="20" height="20" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M10 20l4-16m4 4l4 4-4 4M6 16l-4-4 4-4" />
    </svg>
  );
}
function EditIcon() {
  return (
    <svg width="14" height="14" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M11 5H6a2 2 0 00-2 2v11a2 2 0 002 2h11a2 2 0 002-2v-5m-1.414-9.414a2 2 0 112.828 2.828L11.828 15H9v-2.828l8.586-8.586z" />
    </svg>
  );
}
function RefreshIcon() {
  return (
    <svg width="14" height="14" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
    </svg>
  );
}

export default function DocumentDetail() {
  const { id } = useParams();
  const { classes } = useSession();
  const [doc, setDoc] = useState(null);
  const [events, setEvents] = useState([]);
  const [error, setError] = useState(null);

  useEffect(() => {
    let cancelled = false;
    Promise.all([apiGet(`/documents/${id}`), apiGet(`/documents/${id}/audit`)])
      .then(([d, a]) => { if (!cancelled) { setDoc(d); setEvents(a); } })
      .catch((err) => { if (!cancelled) setError(err.status === 404 ? "This document doesn't exist or isn't in your courses." : err.message); });
    return () => { cancelled = true; };
  }, [id]);

  if (error) return <div className="p-8" role="alert"><p className="text-sm text-red-700">{error}</p><Link to="/documents" className="mt-3 inline-block text-sm text-blue-700 hover:underline">← Back to documents</Link></div>;
  if (!doc) return <div className="p-8 text-sm text-gray-500" role="status">Loading document…</div>;

  const course = classes.find((c) => c.id === doc.class_id) || null;
  const st = documentStatus(doc);
  const r = doc.review;
  const lastBy = (types) => events.find((e) => types.includes(e.type));
  const lastApproval = lastBy(["approve"]);
  const lastEdit = lastBy(["edited", "edit"]);
  const openFlags = r.flagged;
  const reviewTarget = st.key === "processing" ? `/draft-progress/${doc.id}` : `/review/${doc.id}`;

  return (
    <div className="p-8">
      {/* Breadcrumb */}
      <div className="text-sm text-blue-700 font-medium mb-2">
        <Link to="/documents" className="hover:underline">Course documents</Link>{course ? ` · ${COURSE_LABEL(course)}` : ""}
      </div>

      <div className="flex items-start justify-between mb-6">
        <div>
          <h1 className="text-3xl font-bold text-gray-900">{doc.filename}</h1>
          <div className="text-sm text-gray-500 mt-1">{doc.lecture.title}</div>
        </div>
        <span className={`flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold ${st.cls}`}>{st.label}</span>
      </div>

      {doc.error && (
        <div role="alert" className="mb-5 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          Processing failed: {doc.error}
        </div>
      )}

      {/* Top row cards */}
      <div className="grid grid-cols-2 gap-5 mb-5">
        {/* Stored original */}
        <div className="rounded-xl border border-gray-200 bg-white p-5">
          <div className="flex items-center gap-2 mb-3">
            <span className="text-gray-500"><FileIcon /></span>
            <h2 className="font-semibold text-gray-900">Stored original</h2>
          </div>
          <div className="text-sm font-medium text-gray-900 mb-1">{doc.filename}</div>
          <div className="text-xs text-gray-500 mb-1">
            {fileTypeLabel(doc.filename)} · {formatSize(doc.size_bytes)} · Uploaded {formatDateTime(doc.created_at)}
          </div>
          <div className="text-xs text-gray-500 mb-4">Uploaded by {displayName(doc.uploaded_by)} · Retained unchanged</div>
          <div className="flex gap-3">
            <a href={originalUrl(doc.id)} target="_blank" rel="noreferrer"
              className="rounded-lg border border-gray-300 px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 transition-colors">
              View original
            </a>
            <a href={originalUrl(doc.id, { download: true })}
              className="flex items-center gap-1.5 rounded-lg border border-gray-300 px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 transition-colors">
              <DownloadIcon /> Download {fileTypeLabel(doc.filename)}
            </a>
          </div>
        </div>

        {/* Accessible version */}
        <div className="rounded-xl border border-gray-200 bg-white p-5">
          <div className="flex items-center gap-2 mb-3">
            <span className="text-blue-600"><HtmlIcon /></span>
            <h2 className="font-semibold text-gray-900">Accessible version</h2>
          </div>
          <div className="text-sm font-medium text-gray-900 mb-1">
            {r.total ? `${r.total} piece${r.total === 1 ? "" : "s"} drafted by AI` : "No pieces yet"}
          </div>
          <div className="text-xs text-gray-500 mb-1">
            {r.approved + r.exported} approved · {r.awaiting_review} awaiting review · {r.flagged} flagged
          </div>
          <div className="text-xs text-gray-500 mb-4">
            {lastApproval ? `Last approved by ${displayName(lastApproval.actor)} · ${formatDateTime(lastApproval.at)}` : "Not approved yet"}
          </div>
          <div className="flex gap-3">
            <Link to={reviewTarget}
              className="rounded-lg bg-blue-900 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 transition-colors">
              {st.key === "processing" ? "Track progress" : "Review pieces"}
            </Link>
            <Link to={`/approved/${doc.id}`}
              className="flex items-center gap-1.5 rounded-lg border border-gray-300 px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 transition-colors">
              <DownloadIcon /> Publish &amp; download HTML
            </Link>
          </div>
        </div>
      </div>

      {/* Bottom row */}
      <div className="grid grid-cols-2 gap-5">
        {/* Document monitor */}
        <div className="rounded-xl border border-gray-200 bg-white p-5">
          <div className="flex items-center justify-between mb-3">
            <h2 className="font-semibold text-gray-900">Document monitor</h2>
            <span className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${openFlags ? "bg-red-100 text-red-700" : "bg-green-100 text-green-700"}`}>
              {openFlags ? `${openFlags} open flag${openFlags === 1 ? "" : "s"}` : "No open flags"}
            </span>
          </div>
          <p className="text-xs text-gray-500 mb-4">Every change is recorded in the audit history.</p>
          <dl className="text-sm space-y-2">
            <div className="flex gap-2">
              <dt className="w-36 text-gray-500 flex-shrink-0">Latest approval</dt>
              <dd className="text-gray-800">{lastApproval ? `${displayName(lastApproval.actor)} · ${formatDateTime(lastApproval.at)}` : "None yet"}</dd>
            </div>
            <div className="flex gap-2">
              <dt className="w-36 text-gray-500 flex-shrink-0">Piece review</dt>
              <dd className="text-gray-800">{r.approved + r.exported} of {r.total} complete</dd>
            </div>
            <div className="flex gap-2">
              <dt className="w-36 text-gray-500 flex-shrink-0">Last edited by</dt>
              <dd className="text-gray-800">{lastEdit ? `${displayName(lastEdit.actor)} · ${formatDateTime(lastEdit.at)}` : "No human edits yet"}</dd>
            </div>
            <div className="flex gap-2">
              <dt className="w-36 text-gray-500 flex-shrink-0">Processing</dt>
              <dd className="text-gray-800">{doc.progress}% · {doc.pipeline_status}</dd>
            </div>
          </dl>
          <Link to={`/audit/${doc.id}`} className="mt-4 inline-block text-xs text-blue-700 hover:underline">
            View complete audit history →
          </Link>
        </div>

        {/* Update this document */}
        <div className="rounded-xl border border-gray-200 bg-white p-5">
          <h2 className="font-semibold text-gray-900 mb-4">Update this document</h2>
          <div className="flex flex-col gap-3">
            <Link to={`/review/${doc.id}`}
              className="flex items-center gap-2 rounded-lg bg-blue-900 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-800 transition-colors w-full justify-center">
              <EditIcon /> Make edits
            </Link>
            <Link to={`/review/${doc.id}`}
              className="flex items-center gap-2 rounded-lg border border-gray-300 px-4 py-2.5 text-sm font-medium text-gray-700 hover:bg-gray-50 transition-colors w-full justify-center">
              <RefreshIcon /> Regenerate pieces with AI
            </Link>
            <p className="text-xs text-gray-500 text-center">Edits and regenerations create new versions; old ones are kept.</p>
          </div>
        </div>
      </div>
    </div>
  );
}
