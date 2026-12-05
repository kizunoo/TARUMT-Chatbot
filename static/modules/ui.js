import { dom, S, API } from './state.js';
import { escapeHtml, apiFetch } from './utils.js';
import { addListenButtonToMessage } from './voice.js';
import { Chat } from './chat.js';
export const UI = {
  updateAuthUI() {
    if (S.auth) {
      dom.sidebarGuest.classList.add('hidden');
      dom.sidebarUser.classList.remove('hidden');
      dom.sidebarUser.classList.add('flex-col');
      dom.signoutUsername.textContent      = `Sign out ${S.auth.student_name}`;
      dom.sidebarUsernameLabel.textContent = S.auth.student_name || S.auth.student_id;
      if (dom.sidebarStudentIdLabel) dom.sidebarStudentIdLabel.textContent = S.auth.student_id;
      const initials = (S.auth.student_name || S.auth.student_id).substring(0, 2).toUpperCase();
      dom.sidebarAvatar.textContent = initials;
      dom.adminBtn.style.display    = S.auth.is_admin ? 'flex' : 'none';

      // Show dashboard button only for non-admin students
      const dashboardBtn = document.getElementById('dashboard-btn');
      if (dashboardBtn) {
        dashboardBtn.style.display = (!S.auth.is_admin && S.auth.is_student) ? 'flex' : 'none';
      }

      dom.guestBanner.classList.add('hidden');

      // Admin-specific landing suggestions
      if (S.auth.is_admin) {
        const bubbles = document.querySelectorAll('#suggestions-container .suggestion-bubble');
        if (bubbles.length >= 3) {
          bubbles[0].textContent = 'Which students have outstanding fees?';
          bubbles[1].textContent = 'How many students are in FOCS?';
          bubbles[2].textContent = 'List all students enrolled in Web Development.';
        }
      }
      UI.renderSidebarSessions();
    } else {
      dom.sidebarGuest.classList.remove('hidden');
      dom.sidebarUser.classList.add('hidden');
      dom.sidebarUser.classList.remove('flex-col');
      dom.adminBtn.style.display = 'none';
      const dashboardBtn = document.getElementById('dashboard-btn');
      if (dashboardBtn) dashboardBtn.style.display = 'none';
      dom.guestBanner.classList.remove('hidden');
      if (dom.sidebarSessions) dom.sidebarSessions.innerHTML = '';
    }
  },

  async renderSidebarSessions() {
    if (!S.auth || !dom.sidebarSessions) return;
    try {
      const sessions = await apiFetch(API.SESSIONS);
      dom.sidebarSessions.innerHTML = '';
      if (!sessions || sessions.length === 0) return;
      
      sessions.forEach(session => {
        const container = document.createElement('div');
        container.style.position = 'relative';
        container.style.display = 'flex';
        container.style.alignItems = 'center';
        container.style.width = '100%';

        const btn = document.createElement('button');
        btn.className = 'sidebar-auth-btn'; // Use existing class for styling if 'session-btn' doesn't exist
        btn.style.marginTop = '4px';
        btn.style.width = '100%';
        btn.style.justifyContent = 'flex-start';
        btn.style.opacity = session.id === S.sessionId ? '1' : '0.7';
        btn.style.background = session.id === S.sessionId ? 'rgba(255,255,255,0.1)' : 'transparent';
        btn.style.paddingRight = '30px';
        
        btn.innerHTML = `<span style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis;width:100%;text-align:left;">${escapeHtml(session.title)}</span>`;
        
        const delBtn = document.createElement('button');
        delBtn.innerHTML = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="3 6 5 6 21 6"></polyline><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"></path><line x1="10" y1="11" x2="10" y2="17"></line><line x1="14" y1="11" x2="14" y2="17"></line></svg>`;
        delBtn.title = 'Delete Session';
        delBtn.style.position = 'absolute';
        delBtn.style.right = '8px';
        delBtn.style.top = '50%';
        delBtn.style.transform = 'translateY(-50%)';
        delBtn.style.background = 'transparent';
        delBtn.style.border = 'none';
        delBtn.style.color = '#ffffff';
        delBtn.style.cursor = 'pointer';
        delBtn.style.display = 'none';
        delBtn.style.padding = '4px';
        delBtn.style.zIndex = '2';
        
        container.addEventListener('mouseenter', () => delBtn.style.display = 'block');
        container.addEventListener('mouseleave', () => delBtn.style.display = 'none');

        btn.addEventListener('click', async () => {
          if (window.innerWidth <= 768) {
            S.sidebarOpen = false;
            dom.sidebar.classList.add('collapsed');
          }
          await Chat.loadSession(session.id);
        });

        delBtn.addEventListener('click', async (e) => {
          e.stopPropagation();
          try {
            await apiFetch(API.SESSION_DETAIL(session.id), { method: 'DELETE' });
            if (S.sessionId === session.id) {
              Chat.reset();
            } else {
              UI.renderSidebarSessions();
            }
          } catch (err) {
            console.error('Delete failed', err);
          }
        });

        container.appendChild(btn);
        container.appendChild(delBtn);
        dom.sidebarSessions.appendChild(container);
      });
    } catch (e) {
      console.error(e);
    }
  },
};
