// Shared Fetch-based API client (no Axios).
// Session auth + CSRF per Q6: csrftoken cookie is JS-readable, X-CSRFToken is
// attached to unsafe same-origin requests only.

const API_BASE = (
  (import.meta.env && import.meta.env.VITE_API_BASE_URL) ||
  "/api/v1"
).replace(/\/$/, "");

const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS", "TRACE"]);

let csrfInitPromise = null;

export class ApiError extends Error {
  constructor(message, { status = null, data = null } = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.data = data;
  }
}

function getCookie(name) {
  const prefix = `${name}=`;
  return (
    document.cookie
      .split(";")
      .map((part) => part.trim())
      .find((part) => part.startsWith(prefix))
      ?.slice(prefix.length) || null
  );
}

export function getCsrfToken() {
  return getCookie("csrftoken");
}

function resolveUrl(path) {
  if (/^https?:\/\//i.test(path)) {
    return new URL(path);
  }
  const base = API_BASE.endsWith("/") ? API_BASE : `${API_BASE}/`;
  return new URL(`${base}${String(path).replace(/^\//, "")}`, window.location.origin);
}

async function initializeCsrf() {
  const response = await fetch(`${API_BASE}/csrf/`, {
    method: "GET",
    credentials: "include",
    headers: { Accept: "application/json" },
  });
  if (!response.ok) {
    throw new ApiError(
      `CSRF initialization failed with status ${response.status}`,
      { status: response.status }
    );
  }
  if (!getCsrfToken()) {
    throw new ApiError(
      "CSRF initialization succeeded but no csrftoken cookie was set",
      { status: response.status }
    );
  }
}

// Concurrent callers share one in-flight initialization request. The promise
// is released once settled so a failed initialization can be retried later.
async function ensureCsrf() {
  if (getCsrfToken()) {
    return;
  }
  if (!csrfInitPromise) {
    csrfInitPromise = initializeCsrf().finally(() => {
      csrfInitPromise = null;
    });
  }
  await csrfInitPromise;
}

export async function apiRequest(
  path,
  { method = "GET", body, headers = {}, ...rest } = {}
) {
  const httpMethod = String(method).toUpperCase();
  const isSafe = SAFE_METHODS.has(httpMethod);
  const url = resolveUrl(path);
  const sameOrigin = url.origin === window.location.origin;

  if (!isSafe && sameOrigin) {
    await ensureCsrf();
  }

  const requestHeaders = { Accept: "application/json", ...headers };
  let payload;
  if (body !== undefined && body !== null) {
    if (body instanceof FormData) {
      payload = body;
    } else {
      payload = JSON.stringify(body);
      if (!requestHeaders["Content-Type"]) {
        requestHeaders["Content-Type"] = "application/json";
      }
    }
  }

  if (!isSafe && sameOrigin) {
    const token = getCsrfToken();
    if (token) {
      requestHeaders["X-CSRFToken"] = token;
    }
  }

  const response = await fetch(url.toString(), {
    ...rest,
    method: httpMethod,
    credentials: "include",
    headers: requestHeaders,
    body: payload,
  });

  let data = null;
  if (response.status !== 204) {
    const contentType = response.headers.get("content-type") || "";
    if (contentType.includes("application/json")) {
      data = await response.json().catch(() => null);
    } else {
      data = await response.text();
    }
  }

  if (!response.ok) {
    const message =
      (data && (data.detail || (data.error && data.error.message))) ||
      `Request failed with status ${response.status}`;
    throw new ApiError(message, { status: response.status, data });
  }

  return data;
}

export const api = {
  get: (path, options = {}) => apiRequest(path, { ...options, method: "GET" }),
  post: (path, body, options = {}) =>
    apiRequest(path, { ...options, method: "POST", body }),
  put: (path, body, options = {}) =>
    apiRequest(path, { ...options, method: "PUT", body }),
  patch: (path, body, options = {}) =>
    apiRequest(path, { ...options, method: "PATCH", body }),
  delete: (path, options = {}) =>
    apiRequest(path, { ...options, method: "DELETE" }),
};
