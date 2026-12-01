/**
 * Small API helper for authenticated calls to the Django backend.
 *
 * Same setup as auth.js: requests go to `/api/v1/*`, which the Vite dev server
 * proxies to Django, and the session cookie is sent with every request. Django
 * requires the CSRF token (from the `csrftoken` cookie) on anything that is not
 * a GET, so it is attached automatically.
 */
import { getCookie } from "./auth.js";

const API_BASE = "/api/v1";

/** An error with the HTTP status attached, so pages can react to 401/403. */
export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

async function errorFromResponse(response) {
  let message = `Request failed (${response.status}).`;
  try {
    const data = await response.json();
    message = data?.error || data?.detail || message;
  } catch {
    // Non-JSON error body; keep the generic message.
  }
  if (response.status === 401 || response.status === 403) {
    if (!message || message.startsWith("Authentication") || message.startsWith("Request failed")) {
      message = "Please log in again.";
    }
  }
  return new ApiError(message, response.status);
}

async function request(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  const method = (options.method || "GET").toUpperCase();
  if (method !== "GET") {
    const csrf = getCookie("csrftoken");
    if (csrf) headers["X-CSRFToken"] = csrf;
  }

  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, { credentials: "include", ...options, method, headers });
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
