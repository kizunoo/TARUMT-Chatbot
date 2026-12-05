import { STORAGE_TOKEN, S } from './state.js';

export async function apiFetch(url, opts = {}) {
  const headers = { 'Content-Type': 'application/json', ...(opts.headers || {}) };
  if (S.auth?.token) headers['Authorization'] = `Bearer ${S.auth.token}`;
  const res = await fetch(url, { ...opts, headers });
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try { const j = await res.json(); msg = j.detail || msg; } catch (_) {}
    throw new Error(msg);
  }
  if (res.status === 204) return null;
  return res.json();
}

/**
 * cachedFetch — sessionStorage-backed wrapper for stable, non-volatile GET endpoints.
 *
 * Use this for static data that does not change frequently and requires no
 * authentication: e.g. public campus events, bus schedules, fee structures.
 *
 * IMPORTANT: Do NOT use this for:
 *   - /api/chat/stream        (live SSE — never cacheable)
 *   - /auth/me                (session-scoped, user-specific)
 *   - /api/sessions/*         (user-specific chat history)
 *   - Any POST / PATCH / PUT  (mutations must always reach the server)
 *
 * @param {string} url        — The API endpoint URL (GET only).
 * @param {number} ttlSeconds — Cache lifetime in seconds (default: 5 minutes).
 * @returns {Promise<any>}    — Parsed JSON response (from cache or network).
 */
export async function cachedFetch(url, ttlSeconds = 300) {
  const cacheKey  = `__cache__${url}`;
  const metaKey   = `${cacheKey}__ts`;
  const cachedTs  = sessionStorage.getItem(metaKey);
  const now       = Date.now();

  if (cachedTs && (now - Number(cachedTs)) < ttlSeconds * 1000) {
    const raw = sessionStorage.getItem(cacheKey);
    if (raw) {
      try { return JSON.parse(raw); } catch (_) { /* corrupt entry — fall through to network */ }
    }
  }

  // Cache miss or expired — fetch from network (no auth header: public endpoints only)
  const res = await fetch(url);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const data = await res.json();

  try {
    sessionStorage.setItem(cacheKey, JSON.stringify(data));
    sessionStorage.setItem(metaKey,  String(now));
  } catch (_) {
    // sessionStorage quota exceeded — silently degrade to network-only
  }

  return data;
}


export function escapeHtml(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g,  '&amp;')
    .replace(/</g,  '&lt;')
    .replace(/>/g,  '&gt;')
    .replace(/"/g,  '&quot;');
}

export function formatBotMessage(text) {
  if (!text) return '';
  if (typeof marked !== 'undefined') {
    marked.setOptions({ breaks: true, gfm: true });
    return marked.parse(text);
  }
  let html = escapeHtml(text)
    .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
    .replace(/\*(.*?)\*/g,     '<em>$1</em>')
    .replace(/`(.*?)`/g,       '<code>$1</code>')
    .replace(/\n\n/g,          '</p><p>')
    .replace(/\n/g,            '<br/>');
  return `<p>${html}</p>`;
}

export function autoResizeTextarea(el) {
  el.style.height = 'auto';
  el.style.height = Math.min(el.scrollHeight, 180) + 'px';
}

export function showToast(message, duration = 4000) {
  const existing = document.querySelector('.transcript-toast');
  if (existing) existing.remove();
  const toast = document.createElement('div');
  toast.className   = 'transcript-toast';
  toast.innerHTML   = message;
  document.body.appendChild(toast);
  setTimeout(() => { toast.style.opacity = '0'; toast.style.transition = 'opacity .4s'; setTimeout(() => toast.remove(), 400); }, duration);
}