/** Display helpers shared by the document pages. */

export function formatDateTime(value) {
  if (!value) return "";
  return new Date(value).toLocaleString(undefined, {
    month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit",
  });
}

export function formatTime(value) {
  if (!value) return "";
  return new Date(value).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit", second: "2-digit" });
}

export function formatSize(bytes) {
  if (bytes == null) return "";
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

/** "PDF", "DOCX", ... from a filename or extension. */
export function fileTypeLabel(nameOrExt) {
  const ext = (nameOrExt || "").split(".").pop();
  return ext ? ext.toUpperCase() : "FILE";
}

export const COURSE_LABEL = (c) => (c ? `${c.course_code ? `${c.course_code} · ` : ""}${c.name}` : "");

/**
 * One status for a document in lists, combining the pipeline and its review pieces.
 * Returns { key, label, cls } where cls is the badge colour.
 */
export function documentStatus(doc) {
  const r = doc.review || {};
  if (doc.pipeline_status === "failed") return { key: "failed", label: "Failed", cls: "bg-red-100 text-red-800" };
  if (doc.pipeline_status === "rejected") return { key: "failed", label: "Rejected", cls: "bg-red-100 text-red-800" };
  if (doc.pipeline_status === "processing" || r.processing > 0)
    return { key: "processing", label: "Processing", cls: "bg-gray-100 text-gray-700" };
  if (r.flagged > 0) return { key: "flagged", label: "Flagged", cls: "bg-red-100 text-red-800" };
  if (r.awaiting_review > 0) return { key: "awaiting_review", label: "Awaiting review", cls: "bg-yellow-100 text-yellow-800" };
  if (r.total > 0 && r.exported === r.total) return { key: "published", label: "Published", cls: "bg-blue-100 text-blue-800" };
  if (r.total > 0 && r.approved + r.exported === r.total)
    return { key: "approved", label: "Approved", cls: "bg-green-100 text-green-800" };
  return { key: "ready", label: "No pieces to review", cls: "bg-gray-100 text-gray-700" };
}

/** Labels for review piece states (Node.State on the backend). */
export const NODE_STATE = {
  processing: { label: "AI working", cls: "bg-gray-100 text-gray-700" },
  revising: { label: "AI revising", cls: "bg-gray-100 text-gray-700" },
  failed: { label: "Failed", cls: "bg-red-100 text-red-800" },
  ta_review: { label: "Waiting for TA", cls: "bg-yellow-100 text-yellow-800" },
  flagged: { label: "Flagged", cls: "bg-red-100 text-red-800" },
  prof_review: { label: "Waiting for professor", cls: "bg-blue-100 text-blue-800" },
  approved: { label: "Approved", cls: "bg-green-100 text-green-800" },
  exported: { label: "Published", cls: "bg-blue-100 text-blue-800" },
};

export const NODE_KIND = {
  text: "Text", code: "Code", equation: "Equation", image: "Image", graph: "Graph",
  table: "Table", video: "Video", audio: "Audio",
};
