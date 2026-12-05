import { dom, S } from './modules/state.js';
import { Auth } from './modules/auth.js';
import { Chat, Attach, ScanResults } from './modules/chat.js';
import { UI } from './modules/ui.js';
import { autoResizeTextarea } from './modules/utils.js';



// ---------------------------------------------------------------------------
// Lazy module references — populated on first use via dynamic import()
// Heavy modules (admin.js ~14 KB, voice.js ~28 KB, dashboard.js ~7 KB) are
// NOT shipped on the initial page load. They are fetched from the server only
// when the user first navigates to the feature that requires them.
// ---------------------------------------------------------------------------
let _Admin            = null;   // loaded when admin panel opens
let _StudentDashboard = null;   // loaded when dashboard tab opens
let _voiceHandlers    = null;   // loaded when first chat message triggers avatar

/** Returns the Admin module, downloading it on first call. */
async function getAdmin() {
  if (!_Admin) {
    const mod = await import('./modules/admin.js');
    _Admin = mod.Admin;
  }
  return _Admin;
}

/** Returns the StudentDashboard module, downloading it on first call. */
async function getDashboard() {
  if (!_StudentDashboard) {
    const mod = await import('./modules/dashboard.js');
    _StudentDashboard = mod.StudentDashboard;
    // Keep global reference so auth.js can call it after loadUser
    window.StudentDashboard = _StudentDashboard;
  }
  return _StudentDashboard;
}

/**
 * Returns the three voice exports used in main.js, downloading voice.js
 * only on first call. Note: chat.js has its own static import of voice.js
 * for the listen/speak features — this lazy load only defers the avatar
 * initialisation in main.js's bindEvents() from the critical path.
 */
async function getVoiceHandlers() {
  if (!_voiceHandlers) {
    const mod = await import('./modules/voice.js');
    _voiceHandlers = {
      deactivateAvatarMode: mod.deactivateAvatarMode,
      startBlinkLoop:       mod.startBlinkLoop,
      initAvatarToggle:     mod.initAvatarToggle,
    };
  }
  return _voiceHandlers;
}

// Expose getDashboard globally so auth.js can trigger a lazy load after login.
// It mirrors the old `window.StudentDashboard` but works asynchronously.
window._getDashboard = getDashboard;

export function bindEvents() {
  // Avatar / voice initialisation — deferred; fires after first user interaction
  // rather than blocking the initial JS parse & execution budget.
  getVoiceHandlers().then(v => v.initAvatarToggle()).catch(() => {});

  dom.toggleSidebar.addEventListener('click', () => {
    S.sidebarOpen = !S.sidebarOpen;
    dom.sidebar.classList.toggle('collapsed', !S.sidebarOpen);
  });

  dom.newChatBtn.addEventListener('click', async (e) => {
    e.preventDefault();
    e.stopPropagation();
    if (window.innerWidth <= 768) {
      S.sidebarOpen = false;
      dom.sidebar.classList.add('collapsed');
    }
    Chat.reset();
  });

  Chat.restoreLandingSuggestions();

  // Auth
  dom.sidebarSignin.addEventListener('click',   () => Auth.openModal('login'));
  dom.guestSigninLink.addEventListener('click', () => Auth.openModal('login'));
  dom.authModalClose.addEventListener('click',   Auth.closeModal);
  dom.authModal.addEventListener('click', e => { if (e.target === dom.authModal) Auth.closeModal(); });
  dom.tabLogin.addEventListener('click',    () => Auth.switchTab('login'));
  dom.tabRegister.addEventListener('click', () => Auth.switchTab('register'));

  dom.loginForm.addEventListener('submit', async e => {
    e.preventDefault();
    await Auth.login(
      dom.loginStudentId.value.trim(),
      dom.loginPassword.value,
    );
  });

  dom.registerForm.addEventListener('submit', async e => {
    e.preventDefault();
    await Auth.register(
      dom.regStudentId.value.trim(),
      dom.regStudentName.value.trim(),
      dom.regPassword.value,
      document.getElementById('reg-birthday').value,
      document.getElementById('reg-campus').value,
      document.getElementById('reg-is-student').value,
      document.getElementById('reg-faculty').value,
      document.getElementById('reg-academic-level').value,
    );
  });

  // Sign out
  dom.signoutBtn.addEventListener('click', () => dom.signoutModal.classList.add('open'));
  dom.signoutCancelBtn.addEventListener('click', () => dom.signoutModal.classList.remove('open'));
  dom.signoutModal.addEventListener('click', e => { if (e.target === dom.signoutModal) dom.signoutModal.classList.remove('open'); });
  dom.signoutConfirmBtn.addEventListener('click', () => {
    dom.signoutModal.classList.remove('open');
    Auth.signOut();
  });

  // Profile Edit
  dom.profileEditBtn.addEventListener('click',  () => Auth.openProfileModal());
  dom.profileCloseBtn.addEventListener('click', () => Auth.closeProfileModal());
  dom.profileModal.addEventListener('click', e => { if (e.target === dom.profileModal) Auth.closeProfileModal(); });
  dom.profileForm.addEventListener('submit', async e => {
    e.preventDefault();
    await Auth.updateProfile({
      phone_number:      document.getElementById('prof-phone').value.trim()    || null,
      home_address:      document.getElementById('prof-address').value.trim()  || null,
      birthday:          document.getElementById('prof-birthday').value         || null,
      interested_campus: document.getElementById('prof-campus').value           || null,
      is_student:        document.getElementById('prof-is-student').value === 'true',
      faculty_interest:  document.getElementById('prof-faculty').value          || null,
      academic_level:    document.getElementById('prof-academic-level').value   || null,
    });
  });

  // ── Admin ── lazy-loaded on first click ─────────────────────────────────────
  dom.adminBtn.addEventListener('click', async () => {
    const Admin = await getAdmin();
    Admin.open();
  });
  dom.adminCloseBtn.addEventListener('click', async () => {
    if (_Admin) _Admin.close();
  });
  dom.adminOverlay.addEventListener('click', async e => {
    if (e.target === dom.adminOverlay && _Admin) _Admin.close();
  });
  dom.reindexBtn.addEventListener('click', async () => {
    const Admin = await getAdmin();
    Admin.triggerReindex();
  });

  // ── Student Dashboard ── lazy-loaded on first click ─────────────────────────
  const dashboardBtn   = document.getElementById('dashboard-btn');
  const dashboardClose = document.getElementById('dashboard-close-btn');
  const dashboardView  = document.getElementById('student-dashboard-view');

  if (dashboardBtn) {
    dashboardBtn.addEventListener('click', async () => {
      const db = await getDashboard();
      if (S.auth) db.renderProfileData(S.auth);
    });
  }
  if (dashboardClose) {
    dashboardClose.addEventListener('click', async () => {
      const db = await getDashboard();
      db.hide();
    });
  }
  if (dashboardView) {
    dashboardView.addEventListener('click', async e => {
      if (e.target === dashboardView) {
        const db = await getDashboard();
        db.hide();
      }
    });
  }

  // Admin analytics — buttons are inside the admin panel HTML
  document.addEventListener('click', async e => {
    if (e.target && e.target.id === 'analytics-analyze-btn') {
      const Admin = await getAdmin();
      Admin.analyzeConversations();
    }
    if (e.target && e.target.id === 'analytics-export-btn') {
      const Admin = await getAdmin();
      Admin.exportConversations();
    }
  });
  document.addEventListener('keydown', async e => {
    if (e.ctrlKey && e.key === 'Enter') {
      const el = document.getElementById('analytics-prompt');
      if (el && document.activeElement === el) {
        const Admin = await getAdmin();
        Admin.analyzeConversations();
      }
    }
  });


  // Chat input
  dom.chatInput.addEventListener('input', () => { autoResizeTextarea(dom.chatInput); Chat.updateSendBtn(); });
  dom.chatInput.addEventListener('keydown', e => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); Chat.send(); }
  });
  dom.sendBtn.addEventListener('click', () => {
    if (S.isThinking) Chat.stopGeneration();
    else Chat.send();
  });

  // File attachment
  dom.attachBtn.addEventListener('click', () => dom.fileInput.click());
  dom.fileInput.addEventListener('change', () => {
    const file = dom.fileInput.files[0];
    if (!file) return;

    // Show the file chip in the chat input area until the user clicks Send
    S.attachedFile = file;
    Attach.showChip(file);
    Chat.updateSendBtn();
  });

  // Keyboard shortcuts
  document.addEventListener('keydown', async e => {
    if (e.key === 'Escape') {
      Auth.closeModal();
      Auth.closeProfileModal();
      if (_Admin) _Admin.close();
      dom.signoutModal.classList.remove('open');
    }
  });

  // Voice Typing
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (SpeechRecognition) {
    const recognition      = new SpeechRecognition();
    recognition.continuous = false;
    recognition.interimResults = true;
    recognition.lang           = 'en-US';
    let isRecording = false;

    dom.micBtn.addEventListener('click', () => {
      if (isRecording) recognition.stop();
      else recognition.start();
    });
    recognition.onstart  = () => { isRecording = true;  dom.micBtn.classList.add('listening');    dom.chatInput.placeholder = 'Listening...'; };
    recognition.onresult = (event) => {
      let transcript = '';
      for (let i = event.resultIndex; i < event.results.length; ++i) transcript += event.results[i][0].transcript;
      dom.chatInput.value = transcript;
      Chat.updateSendBtn();
    };
    recognition.onend    = () => { isRecording = false; dom.micBtn.classList.remove('listening'); dom.chatInput.placeholder = 'Ask about TARUMT...'; };
    recognition.onerror  = () => { isRecording = false; dom.micBtn.classList.remove('listening'); dom.chatInput.placeholder = 'Ask about TARUMT...'; };
  } else {
    dom.micBtn.style.display = 'none';
  }
}

async function init() {
  bindEvents();
  if (!S.sidebarOpen) dom.sidebar.classList.add('collapsed');
  await Auth.tryAutoLogin();
  UI.updateAuthUI();
}



if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', init);
} else {
  init();
}