// API client. Session lives in HttpOnly cookies; the CSRF token is kept in memory only
// (never localStorage/sessionStorage — CLAUDE.md §5).

const BASE = "/api/v1";
const UNSAFE = new Set(["POST", "PUT", "PATCH", "DELETE"]);

let csrfToken = null;

export class ApiError extends Error {
  constructor(status, body) {
    const err = (body && body.error) || {};
    super(err.message || "Something went wrong. Please try again.");
    this.status = status;
    this.code = err.code || (status === 0 ? "network_error" : "error");
    this.details = err.details || [];
    this.requestId = err.request_id || null;
  }

  /** Map of field name → message, for inline form errors. */
  fieldErrors() {
    const map = {};
    for (const d of this.details) {
      if (d.field) {
        const name = String(d.field).split(".").pop();
        map[name] = map[name] ? `${map[name]} ${d.message}` : d.message;
      }
    }
    return map;
  }
}

// Called when the server says the session is gone (expired, revoked or restricted).
let onUnauthenticated = null;
export function setUnauthenticatedHandler(fn) {
  onUnauthenticated = fn;
}

export function setCsrfToken(token) {
  csrfToken = token || null;
}

export async function loadCsrf() {
  const data = await request("GET", "/auth/csrf");
  csrfToken = data.csrf_token;
  return data;
}

async function send(method, path, body) {
  const headers = { Accept: "application/json" };
  const isForm = typeof FormData !== "undefined" && body instanceof FormData;
  if (body !== undefined && !isForm) headers["Content-Type"] = "application/json";
  if (UNSAFE.has(method) && csrfToken) headers["X-CSRF-Token"] = csrfToken;
  let response;
  try {
    response = await fetch(BASE + path, {
      method,
      headers,
      body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
      credentials: "same-origin",
      cache: "no-store",
    });
  } catch {
    throw new ApiError(0, {
      error: { message: "You appear to be offline. Check your connection and try again." },
    });
  }
  const text = await response.text();
  let data = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
  }
  if (!response.ok) {
    const err = new ApiError(response.status, data);
    if (response.status === 401 && err.code === "unauthenticated" && onUnauthenticated) onUnauthenticated();
    throw err;
  }
  return data;
}

export async function request(method, path, body) {
  if (UNSAFE.has(method) && !csrfToken) await loadCsrf();
  try {
    return await send(method, path, body);
  } catch (err) {
    // A CSRF rejection happens before the server does anything, so one retry is safe.
    if (err instanceof ApiError && err.code === "csrf_failed") {
      await loadCsrf();
      return send(method, path, body);
    }
    throw err;
  }
}

export const api = {
  get: (path) => request("GET", path),
  post: (path, body = {}) => request("POST", path, body),
  patch: (path, body = {}) => request("PATCH", path, body),
  put: (path, body = {}) => request("PUT", path, body),
  /** Multipart upload (FormData); same CSRF and error handling as JSON requests. */
  upload: (path, formData) => request("POST", path, formData),
  del: (path) => request("DELETE", path),
};
