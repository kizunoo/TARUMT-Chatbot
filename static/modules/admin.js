import { API, dom, S } from './state.js';
import { apiFetch, escapeHtml, showToast } from './utils.js';

// ─────────────────────────────────────────────────────────────────────────────
// Internal state
// ─────────────────────────────────────────────────────────────────────────────
let _chatViewEl   = null;   // #admin-user-chat-view (lazily created)
let _rosterEl     = null;   // #admin-roster-section wrapper

// ─────────────────────────────────────────────────────────────────────────────
// Chat-view DOM builder (created once, reused on every drill-down)
// ─────────────────────────────────────────────────────────────────────────────
function _ensureChatView() {
  if (_chatViewEl) return;

  _chatViewEl = document.createElement('div');
  _chatViewEl.id = 'admin-user-chat-view';
  _chatViewEl.style.cssText = `
    display: none;
    flex-direction: column;
    height: 100%;
    animation: fadeSlideIn .25s ease;
  `;
  _chatViewEl.innerHTML = `
    <div id="admin-chat-view-header" style="
      display: flex;
      align-items: center;
      gap: 12px;
      margin-bottom: 20px;
      padding-bottom: 16px;
      border-bottom: 1px solid var(--border, #3c4043);
    ">
      <button id="admin-chat-back-btn" style="
        display: inline-flex;
        align-items: center;
        gap: 6px;
        background: rgba(138,180,248,.10);
        border: 1px solid rgba(138,180,248,.25);
        color: var(--accent, #8ab4f8);
        border-radius: 8px;
        padding: 7px 14px;
        font-size: 13px;
        font-family: inherit;
        cursor: pointer;
        transition: background .2s, border-color .2s;
        flex-shrink: 0;
      ">
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
          <polyline points="15 18 9 12 15 6"/>
        </svg>
        Back to Roster
      </button>
      <div>
        <div id="admin-chat-student-name" style="
          font-size: 15px;
          font-weight: 600;
          color: var(--text-primary, #e3e3e3);
        "></div>
        <div id="admin-chat-student-id" style="
          font-size: 12px;
          color: var(--text-secondary, #9aa0a6);
          margin-top: 2px;
        "></div>
      </div>
    </div>

    <div id="admin-chat-messages" style="
      flex: 1;
      overflow-y: auto;
      display: flex;
      flex-direction: column;
      gap: 12px;
      padding-right: 4px;
      padding-bottom: 8px;
    ">
      <!-- messages injected here -->
    </div>
  `;

  // Inject animation + hover styles once
  if (!document.getElementById('admin-anim-style')) {
    const style = document.createElement('style');
    style.id = 'admin-anim-style';
    style.textContent = `
      @keyframes fadeSlideIn {
        from { opacity: 0; transform: translateX(12px); }
        to   { opacity: 1; transform: translateX(0); }
      }
      #admin-chat-back-btn:hover {
        background: rgba(138,180,248,.18) !important;
        border-color: rgba(138,180,248,.45) !important;
      }
      #admin-roster-section tr[data-clickable] {
        cursor: pointer;
        transition: background .15s;
      }
      #admin-roster-section tr[data-clickable]:hover {
        background: var(--bg-hover, #2a2b2d);
      }
      #admin-roster-section tr[data-clickable]:hover td:first-child {
        color: var(--accent, #8ab4f8);
      }
      .admin-chat-bubble-wrap {
        display: flex;
        flex-direction: column;
        animation: fadeSlideIn .2s ease both;
      }
      .admin-chat-bubble-wrap.user-wrap  { align-items: flex-end; }
      .admin-chat-bubble-wrap.bot-wrap   { align-items: flex-start; }
      .admin-chat-bubble {
        max-width: 78%;
        padding: 10px 14px;
        border-radius: 14px;
        font-size: 13.5px;
        line-height: 1.6;
        word-break: break-word;
        white-space: pre-wrap;
      }
      .admin-chat-bubble.user-bubble {
        background: rgba(138,180,248,.13);
        border: 1px solid rgba(138,180,248,.22);
        color: var(--text-primary, #e3e3e3);
        border-bottom-right-radius: 4px;
      }
      .admin-chat-bubble.bot-bubble {
        background: rgba(255,255,255,.05);
        border: 1px solid rgba(255,255,255,.09);
        color: var(--text-primary, #e3e3e3);
        border-bottom-left-radius: 4px;
      }
      .admin-chat-meta {
        font-size: 11px;
        color: var(--text-secondary, #9aa0a6);
        margin-top: 4px;
        padding: 0 4px;
      }
      .admin-chat-loading {
        display: flex;
        align-items: center;
        gap: 6px;
        padding: 18px 0;
        color: var(--text-secondary, #9aa0a6);
        font-size: 13px;
      }
      .admin-chat-empty {
        text-align: center;
        color: var(--text-secondary, #9aa0a6);
        font-size: 13.5px;
        padding: 40px 0;
        opacity: .8;
      }
    `;
    document.head.appendChild(style);
  }

  // Wire up back button
  _chatViewEl.querySelector('#admin-chat-back-btn').addEventListener('click', () => {
    Admin.showRoster();
  });

  // Append into admin-panel (sibling of roster)
  const panel = document.querySelector('.admin-panel');
  if (panel) panel.appendChild(_chatViewEl);
}

// ─────────────────────────────────────────────────────────────────────────────
// Exported Admin object
// ─────────────────────────────────────────────────────────────────────────────
export const Admin = {
  open() {
    dom.adminOverlay.classList.add('open');
    Admin.loadStats();
    Admin.loadUsers();
    _ensureChatView();
    Admin.showRoster();

    if (dom.reindexBtn && !dom.reindexBtn.onclick) {
      dom.reindexBtn.onclick = () => Admin.triggerReindex();
    }
  },

  close() {
    dom.adminOverlay.classList.remove('open');
    if (S.adminPollTimer) { clearInterval(S.adminPollTimer); S.adminPollTimer = null; }
  },

  // ── View switching ───────────────────────────────────────────────────────

  showRoster() {
    if (!_rosterEl) _rosterEl = document.getElementById('admin-roster-section');
    if (_rosterEl) _rosterEl.style.display = '';
    if (_chatViewEl) _chatViewEl.style.display = 'none';
  },

  showChatView() {
    if (!_rosterEl) _rosterEl = document.getElementById('admin-roster-section');
    if (_rosterEl) _rosterEl.style.display = 'none';
    if (_chatViewEl) {
      _chatViewEl.style.display = 'flex';
      // Re-trigger entry animation
      _chatViewEl.style.animation = 'none';
      void _chatViewEl.offsetWidth;
      _chatViewEl.style.animation = 'fadeSlideIn .25s ease';
    }
  },

  // ── Data loaders ─────────────────────────────────────────────────────────

  async loadStats() {
    try {
      const s = await apiFetch(API.ADMIN_STATS);
      dom.statUsers.textContent    = s.total_users;
      dom.statMessages.textContent = s.total_messages;
      dom.statChunks.textContent   = s.indexed_chunks;
      dom.reindexStatus.textContent = `Re-index status: ${s.reindex_status}`;
    } catch (_) {}
  },

  async loadUsers() {
    try {
      const users = await apiFetch(API.ADMIN_USERS);

      dom.usersTbody.innerHTML = users.map(u => `
        <tr data-clickable
            data-student-id="${escapeHtml(u.student_id)}"
            data-student-name="${escapeHtml(u.student_name)}"
            title="Click to view ${escapeHtml(u.student_name)}'s chat history">
          <td>
            <span style="display:inline-flex;align-items:center;gap:6px;">
              <svg width="10" height="10" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" opacity=".4">
                <polyline points="9 18 15 12 9 6"/>
              </svg>
              ${escapeHtml(u.student_id)}
            </span>
          </td>
          <td>${escapeHtml(u.student_name)}</td>
          <td><span class="role-badge ${u.is_admin ? 'admin' : 'user'}">${u.is_admin ? 'Admin' : 'Student'}</span></td>
          <td>${u.message_count}</td>
          <td>${new Date(u.created_at).toLocaleDateString()}</td>
        </tr>`).join('');

      // Attach click listeners to every row
      dom.usersTbody.querySelectorAll('tr[data-student-id]').forEach(tr => {
        tr.addEventListener('click', () => {
          Admin.viewStudentChats(tr.dataset.studentId, tr.dataset.studentName);
        });
      });

    } catch (_) {}
  },

  // ── Drill-down: individual student chat log ──────────────────────────────

  async viewStudentChats(studentId, studentName) {
    _ensureChatView();

    // Update header labels
    const nameEl = _chatViewEl.querySelector('#admin-chat-student-name');
    const idEl   = _chatViewEl.querySelector('#admin-chat-student-id');
    if (nameEl) nameEl.textContent = studentName;
    if (idEl)   idEl.textContent   = studentId;

    // Switch to chat view (hides roster)
    Admin.showChatView();

    const messagesEl = _chatViewEl.querySelector('#admin-chat-messages');
    if (!messagesEl) return;

    // Loading indicator
    messagesEl.innerHTML = `
      <div class="admin-chat-loading">
        <span class="typing-dot"></span>
        <span class="typing-dot"></span>
        <span class="typing-dot"></span>
        &nbsp; Loading chat history…
      </div>`;

    try {
      const messages = await apiFetch(API.ADMIN_USER_CHATS(studentId));

      if (!messages || messages.length === 0) {
        messagesEl.innerHTML = `
          <div class="admin-chat-empty">
            <svg width="36" height="36" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" style="margin-bottom:12px;opacity:.4;display:block;margin-inline:auto;">
              <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>
            </svg>
            <div>No messages found for this student.</div>
          </div>`;
        return;
      }

      messagesEl.innerHTML = messages.map((m, i) => {
        const isUser  = m.role === 'user';
        const wrapCls = isUser ? 'user-wrap'   : 'bot-wrap';
        const bubCls  = isUser ? 'user-bubble' : 'bot-bubble';
        const label   = isUser ? '👤 Student'  : '🤖 Assistant';
        const ts = new Date(m.timestamp).toLocaleString(undefined, {
          month: 'short', day: 'numeric',
          hour: '2-digit', minute: '2-digit',
        });
        // Strip ||SUGGESTIONS|| block from bot messages for clean display
        const rawContent = isUser
          ? m.content
          : m.content.replace(/\|\|SUGGESTIONS\|\|.*$/s, '').trim();

        return `
          <div class="admin-chat-bubble-wrap ${wrapCls}" style="animation-delay:${Math.min(i * 0.025, 0.5)}s">
            <div class="admin-chat-bubble ${bubCls}">${escapeHtml(rawContent)}</div>
            <div class="admin-chat-meta">${label} &middot; ${ts}</div>
          </div>`;
      }).join('');

      // Scroll to bottom of message list
      messagesEl.scrollTop = messagesEl.scrollHeight;

    } catch (e) {
      messagesEl.innerHTML = `
        <div class="admin-chat-empty" style="color:var(--danger,#f28b82);">
          <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" style="margin-bottom:10px;display:block;margin-inline:auto;opacity:.7;">
            <circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/>
          </svg>
          Failed to load chat history:<br>${escapeHtml(e.message)}
        </div>`;
    }
  },

  // ── Re-index controls ────────────────────────────────────────────────────

  async triggerReindex() {
    dom.reindexBtn.disabled       = true;
    dom.reindexStatus.textContent = 'Starting re-index...';
    try {
      await apiFetch(API.ADMIN_REINDEX, { method: 'POST' });
      Admin.pollReindexStatus();
    } catch (e) {
      dom.reindexStatus.textContent = `Error: ${e.message}`;
      dom.reindexBtn.disabled       = false;
    }
  },

  pollReindexStatus() {
    if (S.adminPollTimer) clearInterval(S.adminPollTimer);
    S.adminPollTimer = setInterval(async () => {
      try {
        const st = await apiFetch(API.ADMIN_STATUS);
        dom.reindexStatus.textContent = `Status: ${st.status} — ${st.progress || ''}`;
        if (st.status === 'done' || st.status === 'error') {
          clearInterval(S.adminPollTimer);
          S.adminPollTimer      = null;
          dom.reindexBtn.disabled = false;
          await Admin.loadStats();
        }
      } catch (_) {}
    }, 5000);
  },
};
