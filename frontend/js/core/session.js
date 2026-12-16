// Current-user state with subscribers. Holds only non-secret profile fields in memory.
import { api, loadCsrf, setCsrfToken } from "./api.js";

let user = null;
const listeners = new Set();

export function currentUser() {
  return user;
}

export function onUserChange(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

function setUser(next) {
  user = next;
  for (const fn of listeners) fn(user);
}

/** Restore the session on page load. Returns the user or null. */
export async function restore() {
  const { authenticated } = await loadCsrf();
  if (!authenticated) {
    setUser(null);
    return null;
  }
  setUser(await api.get("/account/me"));
  return user;
}

/** Apply a login/verify/reset response: {user, csrf_token}. */
export function signedIn(result) {
  setCsrfToken(result.csrf_token);
  setUser(result.user);
}

export async function signOut() {
  try {
    await api.post("/auth/logout");
  } finally {
    setCsrfToken(null);
    setUser(null);
    clearLocalHints();
  }
}

/** The server ended the session (expiry, revocation, restriction): forget it locally. */
export function sessionEnded() {
  if (!user) return;
  setCsrfToken(null);
  setUser(null);
  clearLocalHints();
}

export function updateUser(next) {
  setUser(next);
}

// Non-sensitive UI hints (e.g. chosen onboarding path) — cleared on sign-out for shared devices.
const HINT_KEYS = ["ultron.onboarding.start"];

export function setHint(key, value) {
  try {
    sessionStorage.setItem(key, value);
  } catch {
    /* storage unavailable: hint is optional */
  }
}

export function getHint(key) {
  try {
    return sessionStorage.getItem(key);
  } catch {
    return null;
  }
}

function clearLocalHints() {
  try {
    for (const k of HINT_KEYS) sessionStorage.removeItem(k);
  } catch {
    /* ignore */
  }
}
