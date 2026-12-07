const API_BASE = import.meta.env.VITE_API_URL ?? "/api";

let accessToken = null;
let refreshInFlight = null;
let onSessionExpired = () => {};

export function setSessionExpiredHandler(handler) {
  onSessionExpired = handler;
}

function errorMessage(data, status) {
  const detail = data?.detail;
  if (Array.isArray(detail)) {
    return detail.map((d) => d.msg).join(", ");
  }
  return detail || `API error: ${status}`;
}

async function throwIfError(response) {
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new Error(errorMessage(data, response.status));
  }
}

async function postAuth(path, body) {
  const response = await fetch(`${API_BASE}/auth/${path}`, {
    method: "POST",
    credentials: "include",
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  await throwIfError(response);
  return response.status === 204 ? null : response.json();
}

function startSession(data) {
  accessToken = data.access_token;
  return data.user;
}

export async function register(email, password) {
  return startSession(await postAuth("register", { email, password }));
}

export async function login(email, password) {
  return startSession(await postAuth("login", { email, password }));
}

export async function refreshSession() {
  refreshInFlight ??= postAuth("refresh")
    .then(startSession)
    .finally(() => {
      refreshInFlight = null;
    });
  return refreshInFlight;
}

export async function logout() {
  accessToken = null;
  await postAuth("logout");
}

async function request(path, options = {}, retried = false) {
  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    credentials: "include",
    headers: {
      ...(options.body ? { "Content-Type": "application/json" } : {}),
      ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
      ...options.headers,
    },
  });

  if (response.status === 401 && !retried) {
    try {
      await refreshSession();
    } catch {
      accessToken = null;
      onSessionExpired();
      throw new Error("Session expired, please sign in again.");
    }
    return request(path, options, true);
  }

  await throwIfError(response);
  return response;
}

async function requestJson(path, options) {
  const response = await request(path, options);
  return response.status === 204 ? null : response.json();
}

export async function sendMessage(sessionId, message) {
  return requestJson("/chat", {
    method: "POST",
    body: JSON.stringify({ session_id: sessionId, message }),
  });
}

export async function createSession() {
  return requestJson("/sessions", { method: "POST" });
}

export async function getSessions() {
  return requestJson("/sessions");
}

export async function getSession(sessionId) {
  return requestJson(`/sessions/${sessionId}`);
}

export async function deleteSession(sessionId) {
  return requestJson(`/sessions/${sessionId}`, { method: "DELETE" });
}

export async function exportChecklist(sessionId) {
  const response = await request(`/sessions/${sessionId}/export`);
  const blob = await response.blob();
  const url = window.URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `checklist-${sessionId}.xlsx`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.URL.revokeObjectURL(url);
}
