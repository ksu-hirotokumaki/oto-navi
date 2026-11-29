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
  const result = await response.json();
  if (!Array.isArray(result.items) || !Array.isArray(result.categories)) {
    throw new Error("Invalid search response");
  }
  return result;
}

export async function loadSearch(id, signal) {
  if (id) {
    try {
      return await request(sessionUrl(id), signal);
    } catch (error) {
      if (error.status !== 404) throw error;
    }
  }
  return request("/api/audio-search/", signal);
}

export function saveSearch({ id, session, filters }, signal) {
  if (!session) {
    return request("/api/search-sessions/", signal, "POST", { id, ...filters });
  }

  const changes = Object.fromEntries(
    Object.entries(filters).filter(([key, value]) => value !== session[key]),
  );
  if (!Object.keys(changes).length) return request(sessionUrl(id), signal);
  return request(sessionUrl(id), signal, "PATCH", {
    ...changes,
    revision: session.revision,
  });
}
