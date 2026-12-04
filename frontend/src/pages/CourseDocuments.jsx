import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { apiGet } from "../lib/api.js";
import { documentStatus, fileTypeLabel, formatDateTime, formatSize } from "../lib/format.js";
import { displayName, useSession } from "../lib/session.jsx";

function StatusBadge({ status }) {
  return (
    <span className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium ${status.cls}`}>
      {status.label}
    </span>
  );
}

function UploadIcon() {
  return (
    <svg width="16" height="16" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M4 16v2a2 2 0 002 2h12a2 2 0 002-2v-2M12 4v12M8 8l4-4 4 4" />
    </svg>
  );
}

export default function CourseDocuments() {
  const [params, setParams] = useSearchParams();
  const { classes } = useSession();
  const course = classes.find((c) => c.id === params.get("course")) || classes[0] || null;
  const [docs, setDocs] = useState(null);
  const [error, setError] = useState(null);
  const [statusFilter, setStatusFilter] = useState("all");
  const [typeFilter, setTypeFilter] = useState("all");

  useEffect(() => {
    if (!course) return undefined;
    let cancelled = false;
    let timer;
    const load = () =>
      apiGet(`/classes/${course.id}/documents`)
        .then((data) => {
          if (cancelled) return;
          setDocs(data);
          setError(null);
          // Keep the list fresh while anything is still being processed.
          if (data.some((d) => documentStatus(d).key === "processing")) timer = setTimeout(load, 4000);
        })
        .catch((err) => { if (!cancelled) setError(err.message); });
    setDocs(null);
    load();
    return () => { cancelled = true; clearTimeout(timer); };
  }, [course?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const rows = useMemo(() => (docs || []).map((d) => ({ ...d, st: documentStatus(d) })), [docs]);
  const types = useMemo(() => [...new Set(rows.map((d) => fileTypeLabel(d.filename)))].sort(), [rows]);
  const shown = rows.filter(
    (d) => (statusFilter === "all" || d.st.key === statusFilter) &&
      (typeFilter === "all" || fileTypeLabel(d.filename) === typeFilter),
  );

  const stats = {
    total: rows.length,
    awaitingReview: rows.reduce((n, d) => n + (d.review?.awaiting_review || 0) + (d.review?.flagged || 0), 0),
    published: rows.filter((d) => d.st.key === "published" || d.st.key === "approved").length,
  };

  const action = (doc) => {
    if (doc.st.key === "processing") return { to: `/draft-progress/${doc.id}`, label: "Track progress →" };
    if (doc.st.key === "awaiting_review") return { to: `/review/${doc.id}`, label: "Review →" };
    if (doc.st.key === "flagged") return { to: `/review/${doc.id}`, label: "Resolve →" };
    if (doc.st.key === "approved") return { to: `/approved/${doc.id}`, label: "Publish →" };
    return { to: `/document/${doc.id}`, label: "Open →" };
  };

  if (!course) {
    return (
      <div className="p-8">
        <h1 className="text-3xl font-bold text-gray-900 mb-2">Course documents</h1>
        <p className="text-sm text-gray-600">
          You're not in any courses yet. <Link to="/profile" className="font-semibold text-blue-700 hover:underline">Create a course</Link> or ask a professor to invite you.
        </p>
      </div>
    );
  }

  const selectCls = "rounded-lg border border-gray-300 bg-white px-3 py-1.5 text-sm text-gray-700 hover:bg-gray-50";

  return (
    <div className="p-8">
      {/* Breadcrumb */}
      <div className="text-sm text-blue-700 font-medium mb-2">
        {course.my_role === "ta" ? "TA" : "Instructor"} workspace{course.term ? ` · ${course.term}` : ""}
      </div>

      <div className="flex items-start justify-between mb-6">
        <h1 className="text-3xl font-bold text-gray-900">Course documents</h1>
        <Link
          to={`/upload?course=${course.id}`}
          className="flex items-center gap-2 rounded-lg bg-blue-900 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 transition-colors"
        >
          <UploadIcon />
          Upload document
        </Link>
      </div>

      {error && (
        <div role="alert" className="mb-4 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>
      )}

      {/* Stats row */}
      <div className="grid grid-cols-3 gap-4 mb-8">
        <div className="rounded-xl border border-gray-200 bg-white p-5">
          <div className="text-4xl font-bold text-gray-900">{stats.total}</div>
          <div className="text-sm text-gray-500 mt-1">Course documents</div>
        </div>
        <div className="rounded-xl border border-gray-200 bg-white p-5">
          <div className="text-4xl font-bold text-gray-900">{stats.awaitingReview}</div>
          <div className="text-sm text-gray-500 mt-1">Items awaiting review</div>
        </div>
        <div className="rounded-xl border border-gray-200 bg-white p-5">
          <div className="text-4xl font-bold text-gray-900">{stats.published}</div>
          <div className="text-sm text-gray-500 mt-1">Approved &amp; published</div>
        </div>
      </div>

      {/* Course section */}
      <div className="mb-4 flex items-center justify-between">
        <div>
          <h2 className="text-xl font-bold text-gray-900">{course.name}</h2>
          <div className="text-sm text-gray-500">{[course.course_code, course.subject].filter(Boolean).join(" · ")}</div>
        </div>
        <div className="flex items-center gap-2">
          {classes.length > 1 && (
            <select aria-label="Course" value={course.id} onChange={(e) => setParams({ course: e.target.value })} className={selectCls}>
              {classes.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          )}
          <select aria-label="Filter by status" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} className={selectCls}>
            <option value="all">All statuses</option>
            <option value="processing">Processing</option>
            <option value="awaiting_review">Awaiting review</option>
            <option value="flagged">Flagged</option>
            <option value="approved">Approved</option>
            <option value="published">Published</option>
            <option value="failed">Failed</option>
          </select>
          <select aria-label="Filter by type" value={typeFilter} onChange={(e) => setTypeFilter(e.target.value)} className={selectCls}>
            <option value="all">All types</option>
            {types.map((t) => <option key={t} value={t}>{t}</option>)}
          </select>
        </div>
      </div>

      {/* Table */}
      <div className="rounded-xl border border-gray-200 overflow-hidden">
        <table className="w-full text-sm">
          <thead>
            <tr className="bg-gray-50 border-b border-gray-200">
              <th className="text-left px-5 py-3 font-semibold text-gray-600">Document</th>
              <th className="text-left px-4 py-3 font-semibold text-gray-600">Status</th>
              <th className="text-left px-4 py-3 font-semibold text-gray-600">Uploaded by</th>
              <th className="text-left px-4 py-3 font-semibold text-gray-600">Updated</th>
              <th className="text-left px-4 py-3 font-semibold text-gray-600">Audit Log</th>
              <th className="text-left px-4 py-3 font-semibold text-gray-600">Action</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-gray-100">
            {docs === null && !error && (
              <tr><td colSpan={6} className="px-5 py-12 text-center text-sm text-gray-400" role="status">Loading documents…</td></tr>
            )}
            {docs !== null && shown.length === 0 && (
              <tr>
                <td colSpan={6} className="px-5 py-12 text-center text-sm text-gray-400">
                  {rows.length === 0
                    ? "No documents in this course yet. Upload a file to create the first accessible draft."
                    : "No documents match these filters."}
                </td>
              </tr>
            )}
            {shown.map((doc) => {
              const next = action(doc);
              return (
                <tr key={doc.id} className="hover:bg-gray-50 transition-colors">
                  <td className="px-5 py-4">
                    <Link to={`/document/${doc.id}`} className="font-semibold text-gray-900 hover:underline">{doc.filename}</Link>
                    <div className="text-xs text-gray-500 mt-0.5">
                      {fileTypeLabel(doc.filename)} original · {formatSize(doc.size_bytes)} · {doc.lecture?.title}
                    </div>
                    {doc.review?.total > 0 && (
                      <div className="text-xs text-gray-500 mt-0.5">
                        {doc.review.total} piece{doc.review.total === 1 ? "" : "s"} · {doc.review.approved + doc.review.exported} approved
                      </div>
                    )}
                  </td>
                  <td className="px-4 py-4"><StatusBadge status={doc.st} /></td>
                  <td className="px-4 py-4 text-gray-700">{displayName(doc.uploaded_by)}</td>
                  <td className="px-4 py-4 text-gray-600 text-xs">{formatDateTime(doc.updated_at)}</td>
                  <td className="px-4 py-4">
                    <Link to={`/audit/${doc.id}`} className="text-blue-700 hover:underline text-xs font-medium">Audit log</Link>
                  </td>
                  <td className="px-4 py-4">
                    <Link to={next.to} className="text-blue-700 hover:underline text-sm font-medium">{next.label}</Link>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>

        <div className="flex items-center justify-between px-5 py-3 bg-gray-50 border-t border-gray-200 text-xs text-gray-500">
          <span>Showing {shown.length} of {rows.length} documents in this course</span>
          <div className="flex gap-4">
            <Link to="/review-queue" className="text-blue-700 hover:underline">View review queue →</Link>
          </div>
        </div>
      </div>
    </div>
  );
}
