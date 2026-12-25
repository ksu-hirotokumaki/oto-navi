const storageKey = "otonavi.searchSessionId";

export function savedSearchId() {
  try {
    return window.sessionStorage.getItem(storageKey);
  } catch {
    return null;
  }
}

export function rememberSearch(id) {
  try {
    if (id) window.sessionStorage.setItem(storageKey, id);
    else window.sessionStorage.removeItem(storageKey);
  } catch {
    // A browser that blocks tab storage can still keep the current search in memory.
  }
}

function sessionUrl(id) {
  return `/api/search-sessions/${encodeURIComponent(id)}/`;
}

async function request(url, signal, method = "GET", data) {
  const options = { method, signal, cache: "no-store" };
  if (data) {
    const csrfCookie = document.cookie.split("; ").find((value) => value.startsWith("csrftoken="));
    options.headers = {
      "Content-Type": "application/json",
      "X-CSRFToken": csrfCookie?.slice("csrftoken=".length) ?? "",
    };
    options.body = JSON.stringify(data);
  }

  const response = await fetch(url, options);
  if (!response.ok) {
    const error = new Error("Search request failed");
    error.status = response.status;
    throw error;
  }
  return response.json();
}

async function requestSearch(url, signal, method, data) {
  const result = await request(url, signal, method, data);
  if (!Array.isArray(result.items) || !Array.isArray(result.categories)) {
    throw new Error("Invalid search response");
  }
  return result;
}

export async function loadSearch(id, signal) {
  if (id) {
    try {
      return await requestSearch(sessionUrl(id), signal);
    } catch (error) {
      if (error.status !== 404) throw error;
    }
  }
  return requestSearch("/api/audio-search/", signal);
}

export function clarifySearch(filters, preference, signal, useModel = false) {
  return request("/api/search-clarification/", signal, "POST", {
    ...filters, preference, use_model: useModel,
  });
}

export async function askSearchAgent(filters, preference, signal, followUp) {
  const result = await request("/api/search-agent/", signal, "POST", {
    ...filters, preference, ...(followUp ? { follow_up: followUp } : {}),
  });
  const { kind, category } = result?.filters ?? {};
  if (["", "bgm", "sfx"].includes(kind) && typeof category === "string") {
    if (result.action === "search" && Array.isArray(result.results?.items)
      && Array.isArray(result.results.categories)) return result;
    if (result.action === "ask" && typeof result.question === "string" && result.question.trim()) return result;
    if (result.action === "fallback" && typeof result.message === "string" && result.message.trim()) return result;
  }
  throw new Error("Invalid search agent response");
}

export function saveComparison(sessionId, feedback, signal) {
  return request(`${sessionUrl(sessionId)}comparisons/`, signal, "POST", feedback);
}

export function saveListeningFeedback(sessionId, feedback, signal) {
  return requestSearch(`${sessionUrl(sessionId)}listening-feedback/`, signal, "POST", feedback);
}

export function saveSearch({ id, session, filters }, signal) {
  if (!session) {
    return requestSearch("/api/search-sessions/", signal, "POST", { id, ...filters });
  }

  const changes = Object.fromEntries(
    Object.entries(filters).filter(([key, value]) => value !== session[key]),
  );
  if (!Object.keys(changes).length) return requestSearch(sessionUrl(id), signal);
  return requestSearch(sessionUrl(id), signal, "PATCH", {
    ...changes,
    revision: session.revision,
  });
}
