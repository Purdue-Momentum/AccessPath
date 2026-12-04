/**
 * Small API helper for authenticated calls to the Django backend.
 *
 * Same setup as auth.js: requests go to `/api/v1/*`, which the Vite dev server
 * proxies to Django, and the session cookie is sent with every request. Django
 * requires the CSRF token (from the `csrftoken` cookie) on anything that is not
 * a GET, so it is attached automatically.
 */
import { getCookie } from "./auth.js";

export const API_BASE = "/api/v1";

/** An error with the HTTP status attached, so pages can react to 401/403/404. */
export class ApiError extends Error {
  constructor(message, status, fields = null) {
    super(message);
    this.status = status;
    this.fields = fields; // per-field validation errors, e.g. { password: ["Too short."] }
  }
}

function firstMessage(data) {
  if (!data || typeof data !== "object") return null;
  if (typeof data.error === "string") return data.error;
  if (typeof data.detail === "string") return data.detail;
  for (const value of Object.values(data)) {
    if (Array.isArray(value) && typeof value[0] === "string") return value[0];
    if (typeof value === "string") return value;
  }
  return null;
}

async function errorFromResponse(response) {
  let data = null;
  try {
    data = await response.json();
  } catch {
    // Non-JSON error body.
  }
  let message = firstMessage(data) || `Request failed (${response.status}).`;
  if (response.status === 401 || (response.status === 403 && /credentials/i.test(message))) {
    message = "Please log in again.";
  }
  if (response.status === 429) message = "Too many attempts. Please wait a bit and try again.";
  const fields = data && typeof data === "object" && !data.detail && !data.error ? data : null;
  return new ApiError(message, response.status, fields);
}

async function request(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  const method = (options.method || "GET").toUpperCase();
  if (method !== "GET") {
    const csrf = getCookie("csrftoken");
    if (csrf) headers["X-CSRFToken"] = csrf;
  }
  let body = options.body;
  if (options.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.json);
  }

  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, { credentials: "include", method, headers, body });
  } catch {
    throw new ApiError("Could not reach the server. Is the backend running?", 0);
  }
  if (!response.ok) throw await errorFromResponse(response);
  return response.status === 204 ? null : response.json();
}

/** GET a JSON resource, e.g. apiGet("/classes"). */
export function apiGet(path) {
  return request(path);
}

/** POST JSON, e.g. apiPost("/nodes/123/approve", { comment: "" }). */
export function apiPost(path, json = {}) {
  return request(path, { method: "POST", json });
}

/** PATCH JSON, e.g. apiPatch("/classes/1/lectures/2", { ta_context: "..." }). */
export function apiPatch(path, json = {}) {
  return request(path, { method: "PATCH", json });
}

/**
 * Upload files to a lecture.
 * Resolves to { results: [{ id, filename, s3_key }, ...] }.
 */
export function uploadFiles(classId, lectureId, files) {
  const body = new FormData();
  body.append("lecture_id", lectureId);
  for (const file of files) body.append("files", file);
  // Do not set Content-Type: the browser adds the multipart boundary itself.
  return request(`/uploads/classes/${classId}/files/`, { method: "POST", body });
}

/** URL of the original uploaded file (opens inline; download=true saves it). */
// The picture of one page of the original, rendered at upload (PIPELINE_REWORK.md R1).
export function pageImageUrl(documentId, page) {
  return `${API_BASE}/documents/${documentId}/pages/${page}`;
}

export function originalUrl(documentId, { download = false } = {}) {
  return `${API_BASE}/documents/${documentId}/original${download ? "?download=1" : ""}`;
}
