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

function parseEvent(raw) {
  let event = "message";
  const dataLines = [];
  for (const line of raw.split("\n")) {
    if (line.startsWith("event:")) event = line.slice(6).trim();
    else if (line.startsWith("data:")) dataLines.push(line.slice(5).trimStart());
  }
  return { event, data: JSON.parse(dataLines.join("\n")) };
}

export async function streamMessage(sessionId, message, { onUserMessage, onToken } = {}) {
  const response = await request("/chat/stream", {
    method: "POST",
    body: JSON.stringify({ session_id: sessionId, message }),
  });

  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";

  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += value;

    let boundary;
    while ((boundary = buffer.indexOf("\n\n")) !== -1) {
      const { event, data } = parseEvent(buffer.slice(0, boundary));
      buffer = buffer.slice(boundary + 2);

      if (event === "user_message") onUserMessage?.(data);
      else if (event === "token") onToken?.(data.text);
      else if (event === "done") return data;
      else if (event === "error") throw new Error(data.detail);
    }
  }

  throw new Error("The reply was interrupted. Please try again.");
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
