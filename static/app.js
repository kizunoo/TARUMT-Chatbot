'use strict';
/* ============================================================
   app.js — TARUMT Bot Frontend v3.0
   Changes from v2:
     - Auth uses student_id + student_name (no username/email)
     - Linear chat history from GET /api/chat/history (no localStorage)
     - File attachment: paperclip → POST /api/chat/upload → grade context
     - Dropped multi-session sidebar (single continuous history per student)
     - Admin table updated for student_id / student_name columns
   ============================================================ */

// ================================================================
// CONFIG
// ================================================================
const API = {
  LOGIN:         '/auth/login',
  REGISTER:      '/auth/register',
  ME:            '/auth/me',
  CHAT:          '/api/chat',
  CHAT_STREAM:   '/api/chat/stream',
  CHAT_HISTORY:  '/api/chat/history',
  CHAT_UPLOAD:   '/api/v1/scan-results',
  SESSIONS:      '/api/sessions',
  SESSION_DETAIL: (id) => `/api/sessions/${id}`,
  ADMIN_USERS:    '/admin/users',
  ADMIN_STATS:    '/admin/stats',
  ADMIN_REINDEX:  '/admin/reindex',
  ADMIN_STATUS:   '/admin/reindex/status',
  ADMIN_CONVOS:   '/admin/conversations',
  ADMIN_ANALYZE:  '/admin/analyze',
};

const GUEST_MSG_LIMIT = 10;
const STORAGE_TOKEN   = 'tarumt_token';

// ================================================================
// SMART TTS ENGINE (Web Speech API)
// ================================================================
const synth = window.speechSynthesis;
let availableVoices = [];

function loadVoices() {
  availableVoices = synth.getVoices();
}
loadVoices();
if (synth.onvoiceschanged !== undefined) {
  synth.onvoiceschanged = loadVoices;
}

function getRealisticFemaleVoice() {
  let best = availableVoices.find(v => v.name.includes('Natural') && (v.name.includes('Jenny') || v.name.includes('Aria') || v.name.includes('Sonia')));
  if (!best) best = availableVoices.find(v => v.name.includes('Google') && v.name.includes('Female'));
  if (!best) best = availableVoices.find(v => v.name.includes('Google US English'));
  if (!best) best = availableVoices.find(v => v.name.includes('Samantha'));
  if (!best) best = availableVoices.find(v => v.lang.startsWith('en') && !v.name.includes('David') && !v.name.includes('Mark'));
  return best || availableVoices.find(v => v.lang.startsWith('en')) || availableVoices[0];
}

function addListenButtonToMessage(messageContainer, textToRead) {
  const actionRow = document.createElement('div');
  actionRow.className = 'action-btn-row';

  const listenBtn = document.createElement('button');
  listenBtn.className = 'listen-btn';
  listenBtn.title = 'Listen';
  listenBtn.innerHTML = `
    <svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
      <polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"></polygon>
      <path d="M15.54 8.46a5 5 0 0 1 0 7.07"></path>
      <path d="M19.07 4.93a10 10 0 0 1 0 14.14"></path>
    </svg>`;

  listenBtn.addEventListener('click', () => {
    if (synth.speaking) {
      synth.cancel();
      listenBtn.classList.remove('playing');
      return;
    }
    const utterance = new SpeechSynthesisUtterance(textToRead);
    const voice = getRealisticFemaleVoice();
    if (voice) utterance.voice = voice;
    utterance.pitch = 1.05;
    utterance.rate  = 1.0;
    utterance.onstart = () => listenBtn.classList.add('playing');
    utterance.onend   = () => listenBtn.classList.remove('playing');
    utterance.onerror = () => listenBtn.classList.remove('playing');
    synth.speak(utterance);
  });

  actionRow.appendChild(listenBtn);
  messageContainer.appendChild(actionRow);
}

// ================================================================
// STATE
// ================================================================
const S = {
  mode:                  'landing',
  auth:                  null,       // null | { token, student_id, student_name, is_admin, ... }
  sessionId:             null,
  renderedMessages:      [],         // [{ role, content, rowEl }]
  isThinking:            false,
  currentAbortController: null,
  sidebarOpen:           window.innerWidth > 640,
  adminPollTimer:        null,
  isAvatarMode:          false,
  // File attachment state
  attachedFile:          null,       // File object or null
  attachedContext:       null,       // Extracted grades string from upload response
};

// ================================================================
// DOM REFS
// ================================================================
const $ = id => document.getElementById(id);
const dom = {
  sidebar:           $('sidebar'),
  toggleSidebar:     $('toggle-sidebar-btn'),
  newChatBtn:        $('new-chat-btn'),
  sidebarSessions:   $('sidebar-sessions'),
  sidebarGuest:      $('sidebar-guest'),
  sidebarUser:       $('sidebar-user'),
  sidebarSignin:     $('sidebar-signin-btn'),
  adminBtn:          $('admin-btn'),
  signoutBtn:        $('signout-btn'),
  signoutUsername:   $('signout-username'),

  signoutModal:      $('signout-modal'),
  signoutCancelBtn:  $('signout-cancel-btn'),
  signoutConfirmBtn: $('signout-confirm-btn'),

  // Profile Modal
  profileEditBtn:    $('profile-edit-btn'),
  sidebarAvatar:     $('sidebar-avatar'),
  sidebarUsernameLabel:  $('sidebar-username-label'),
  sidebarStudentIdLabel: $('sidebar-studentid-label'),
  profileModal:      $('profile-modal'),
  profileCloseBtn:   $('profile-close-btn'),
  profileForm:       $('profile-form'),
  profileSaveBtn:    $('profile-save-btn'),
  profileError:      $('profile-error'),

  landingView:       $('landing-view'),
  chatView:          $('chat-view'),
  messagesContainer: $('messages-container'),
  messagesInner:     $('messages-inner'),

  inputSection:      $('input-section'),
  suggestionsContainer: $('suggestions-container'),
  chatInput:         $('chat-input'),
  sendBtn:           $('send-btn'),
  micBtn:            $('mic-btn'),
  guestBanner:       $('guest-banner'),
  guestSigninLink:   $('guest-signin-link'),

  // File attach
  attachBtn:         $('attach-btn'),
  fileInput:         $('file-input'),
  attachPreview:     $('attachment-preview-zone'),

  authModal:         $('auth-modal'),
  authModalClose:    $('auth-modal-close'),
  tabLogin:          $('tab-login'),
  tabRegister:       $('tab-register'),
  loginForm:         $('login-form'),
  registerForm:      $('register-form'),
  loginStudentId:    $('login-student-id'),
  loginPassword:     $('login-password'),
  loginBtn:          $('login-btn'),
  loginError:        $('login-error'),
  regStudentId:      $('reg-student-id'),
  regStudentName:    $('reg-student-name'),
  regPassword:       $('reg-password'),
  registerBtn:       $('register-btn'),
  registerError:     $('register-error'),

  adminOverlay:      $('admin-overlay'),
  adminCloseBtn:     $('admin-close-btn'),
  statUsers:         $('stat-users'),
  statMessages:      $('stat-messages'),
  statChunks:        $('stat-chunks'),
  reindexBtn:        $('reindex-btn'),
  reindexStatus:     $('reindex-status'),
  usersTbody:        $('users-tbody'),

  // Avatar Mode
  avatarModeIcon:    $('avatar-mode-icon'),
  avatarContainer:   $('avatar-view-container'),
  avatarCharacter:   $('avatar-character'),
  avatarSubtitles:   $('avatar-subtitles'),
  avatarPulseRing:   $('avatar-pulse-ring'),
  avatarStatusDot:   document.querySelector('.avatar-status-dot'),
  avatarStatusText:  $('avatar-status-text'),
};

// ================================================================
// AVATAR MODE
// ================================================================
const VISEMES = {
  happy: '/static/images/avatar_happy.png',
  l:     '/static/images/avatar_l.png',
  qwoo:  '/static/images/avatar_q w oo.png',
  fv:    '/static/images/avatar_f v.png',
  th:    '/static/images/avatar_th.png',
  bmp:   '/static/images/avatar_b m p.png',
  r:     '/static/images/avatar_r.png',
  ch:    '/static/images/avatar_ch j sh.png',
  cons:  '/static/images/avatar_c d g k n s t x y z.png',
  ee:    '/static/images/avatar_ee.png',
  o:     '/static/images/avatar_o.png',
  aei:   '/static/images/avatar_a e i.png'
};
const BLINK_VISEMES = {
  happy: '/static/images/avatar_blink_happy.png',
  l:     '/static/images/avatar_blink_l.png',
  qwoo:  '/static/images/avatar_blink_q w oo.png',
  fv:    '/static/images/avatar_blink_f v.png',
  th:    '/static/images/avatar_blink_th.png',
  bmp:   '/static/images/avatar_blink_b m p.png',
  r:     '/static/images/avatar_blink_r.png',
  ch:    '/static/images/avatar_blink_ch j sh.png',
  cons:  '/static/images/avatar_blink_c d g k n s t x y z.png',
  ee:    '/static/images/avatar_blink_ee.png',
  o:     '/static/images/avatar_blink_o.png',
  aei:   '/static/images/avatar_blink_a e i.png'
};

let currentViseme = 'happy';
let isBlinking    = false;
let blinkTimer    = null;
let mouthRelaxTimer = null;

function setViseme(key) {
  currentViseme = key;
  if (!isBlinking && dom.avatarCharacter) dom.avatarCharacter.src = VISEMES[key];
}

function scheduleBlink() {
  if (!S.isAvatarMode) return;
  clearTimeout(blinkTimer);
  const nextBlink = Math.random() * 3000 + 2500;
  blinkTimer = setTimeout(() => {
    if (!S.isAvatarMode || !dom.avatarCharacter || S.isThinking || window.speechSynthesis.speaking) {
      scheduleBlink(); return;
    }
    isBlinking = true;
    dom.avatarCharacter.src = BLINK_VISEMES[currentViseme];
    setTimeout(() => {
      isBlinking = false;
      if (dom.avatarCharacter) dom.avatarCharacter.src = VISEMES[currentViseme];
      scheduleBlink();
    }, 150);
  }, nextBlink);
}

function setAvatarStatus(state) {
  const dot  = dom.avatarStatusDot;
  const text = dom.avatarStatusText;
  const ring = dom.avatarPulseRing;
  const img  = dom.avatarCharacter;
  if (!dot || !text) return;
  dot.className = 'avatar-status-dot' + (state !== 'ready' ? ' ' + state : '');
  clearTimeout(blinkTimer);
  if (state === 'ready') {
    text.textContent = 'Ready';
    if (ring) ring.classList.remove('active');
    if (img)  img.classList.remove('speaking');
    isBlinking = false; setViseme('happy'); scheduleBlink();
  } else if (state === 'thinking') {
    text.textContent = 'Thinking…';
    if (ring) ring.classList.remove('active');
    if (img)  img.classList.remove('speaking');
    isBlinking = true; currentViseme = 'happy';
    if (img) img.src = BLINK_VISEMES.happy;
  } else if (state === 'speaking') {
    text.textContent = 'Speaking';
    if (ring) ring.classList.add('active');
    if (img)  img.classList.add('speaking');
    isBlinking = false;
  }
}

function getVisemeForWord(word) {
  if (!word) return 'happy';
  const w = word.toLowerCase().replace(/[^a-z]/g, '');
  if (w.startsWith('b') || w.startsWith('m') || w.startsWith('p')) return 'bmp';
  if (w.startsWith('f') || w.startsWith('v') || w.includes('ph'))  return 'fv';
  if (w.startsWith('th')) return 'th';
  if (w.startsWith('ch') || w.startsWith('sh') || w.startsWith('j') || w.startsWith('ge')) return 'ch';
  if (w.startsWith('w')  || w.startsWith('wh') || w.startsWith('qu') || w.includes('oo'))  return 'qwoo';
  if (w.startsWith('o')  || w.includes('ou')   || w.includes('ow')  || w.includes('oa'))   return 'o';
  if (w.includes('ee')   || w.includes('ea')   || w.startsWith('i')) return 'ee';
  if (w.includes('a')    || w.includes('e')    || w.includes('ai')   || w.includes('ay'))   return 'aei';
  if (w.startsWith('l')) return 'l';
  if (w.startsWith('r')) return 'r';
  return 'cons';
}

function stripMarkdown(raw) {
  return raw
    .replace(/\|\|SUGGESTIONS\|\|[\s\S]*/gi, '')
    .replace(/!\[[^\]]*\]\([^)]*\)/g, '')
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .replace(/^#{1,6}[ \t]+/gm, '')
    .replace(/\*{3}([^*]+)\*{3}/g, '$1')
    .replace(/_{3}([^_]+)_{3}/g, '$1')
    .replace(/\*{2}([^*]+)\*{2}/g, '$1')
    .replace(/_{2}([^_]+)_{2}/g, '$1')
    .replace(/\*([^*\n]+)\*/g, '$1')
    .replace(/_([^_\n]+)_/g, '$1')
    .replace(/~~([^~]+)~~/g, '$1')
    .replace(/`{3}[^`]*`{3}/g, '')
    .replace(/`[^`\n]*`/g, '')
    .replace(/^[ \t]*>[ \t]?/gm, '')
    .replace(/^[ \t]*[-*_]{3,}[ \t]*$/gm, '')
    .replace(/[*_`~]/g, '')
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}

function speakAIResponse(text) {
  if (window.speechSynthesis.speaking) window.speechSynthesis.cancel();
  const cleanText = stripMarkdown(text);
  if (S.isAvatarMode && dom.avatarSubtitles) dom.avatarSubtitles.textContent = cleanText;
  if (!S.isAvatarMode) return;
  const utterance  = new SpeechSynthesisUtterance(cleanText);
  utterance.voice  = getRealisticFemaleVoice();
  utterance.pitch  = 1.05;
  utterance.rate   = 1.0;
  utterance.onstart    = () => { setAvatarStatus('speaking'); setViseme('happy'); };
  utterance.onboundary = (event) => {
    if (event.name === 'word') {
      clearTimeout(mouthRelaxTimer);
      const remaining = cleanText.slice(event.charIndex);
      const wordMatch = remaining.match(/^([a-zA-Z0-9']+)/);
      if (wordMatch) {
        setViseme(getVisemeForWord(wordMatch[1]));
        mouthRelaxTimer = setTimeout(() => { if (window.speechSynthesis.speaking) setViseme('happy'); }, 180);
      }
    }
  };
  utterance.onend   = () => { setViseme('happy'); setAvatarStatus('ready'); };
  utterance.onerror = () => { setViseme('happy'); setAvatarStatus('ready'); };
  window.speechSynthesis.speak(utterance);
}

function deactivateAvatarMode() {
  S.isAvatarMode = false;
  clearTimeout(blinkTimer); clearTimeout(mouthRelaxTimer);
  dom.avatarContainer.style.display = 'none';
  if (window.speechSynthesis.speaking) window.speechSynthesis.cancel();
  isBlinking = false; setViseme('happy');
  if (dom.avatarSubtitles) dom.avatarSubtitles.textContent = 'Ask me anything about TARUMT!';
  setAvatarStatus('ready');
  if (dom.avatarModeIcon) { dom.avatarModeIcon.style.color = ''; dom.avatarModeIcon.style.filter = ''; }
}

document.addEventListener('DOMContentLoaded', () => {
  const avatarModeIcon = dom.avatarModeIcon;
  if (avatarModeIcon) {
    avatarModeIcon.addEventListener('click', () => {
      S.isAvatarMode = !S.isAvatarMode;
      if (S.isAvatarMode) {
        dom.avatarContainer.style.display = 'flex';
        dom.avatarContainer.classList.toggle('landing', S.mode === 'landing');
        avatarModeIcon.style.color  = '#3b82f6';
        avatarModeIcon.style.filter = 'drop-shadow(0 0 6px #3b82f6)';
        setAvatarStatus('ready');
      } else {
        deactivateAvatarMode();
      }
    });
  }
});

// ================================================================
// HTTP HELPERS
// ================================================================
async function apiFetch(url, opts = {}) {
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

// ================================================================
// AUTH MODULE
// ================================================================
const Auth = {
  openModal(tab = 'login') {
    dom.authModal.classList.add('open');
    Auth.switchTab(tab);
    setTimeout(() => {
      if (tab === 'login') dom.loginStudentId.focus();
      else dom.regStudentId.focus();
    }, 200);
  },

  closeModal() {
    dom.authModal.classList.remove('open');
    dom.loginError.textContent    = '';
    dom.registerError.textContent = '';
    dom.loginForm.reset();
    dom.registerForm.reset();
  },

  switchTab(tab) {
    const isLogin = tab === 'login';
    dom.tabLogin.classList.toggle('active', isLogin);
    dom.tabRegister.classList.toggle('active', !isLogin);
    dom.loginForm.classList.toggle('hidden', !isLogin);
    dom.registerForm.classList.toggle('hidden', isLogin);
  },

  async login(student_id, password) {
    dom.loginBtn.disabled      = true;
    dom.loginError.textContent = '';
    try {
      const data = await apiFetch(API.LOGIN, {
        method: 'POST',
        body:   JSON.stringify({ student_id: student_id.toUpperCase(), password }),
      });
      localStorage.setItem(STORAGE_TOKEN, data.access_token);
      await Auth.loadUser(data.access_token);
      Auth.closeModal();
      await Chat.loadHistory();     // Load full linear history from DB
      UI.updateAuthUI();
    } catch (e) {
      dom.loginError.textContent = e.message;
    } finally {
      dom.loginBtn.disabled = false;
    }
  },

  async register(student_id, student_name, password, birthday, interested_campus, is_student, faculty_interest, academic_level) {
    dom.registerBtn.disabled      = true;
    dom.registerError.textContent = '';
    try {
      await apiFetch(API.REGISTER, {
        method: 'POST',
        body: JSON.stringify({
          student_id:        student_id.toUpperCase(),
          student_name:      student_name,
          password:          password,
          birthday:          birthday   || null,
          interested_campus: interested_campus || null,
          is_student:        is_student === 'true',
          faculty_interest:  faculty_interest  || null,
          academic_level:    academic_level    || null,
        }),
      });
      await Auth.login(student_id, password);
    } catch (e) {
      dom.registerError.textContent = e.message;
      dom.registerBtn.disabled      = false;
    }
  },

  async loadUser(token) {
    const user = await apiFetch(API.ME, {
      headers: { Authorization: `Bearer ${token}` },
    });
    S.auth = {
      token,
      student_id:        user.student_id,
      student_name:      user.student_name,
      is_admin:          user.is_admin,
      phone_number:      user.phone_number,
      home_address:      user.home_address,
      birthday:          user.birthday,
      interested_campus: user.interested_campus,
      is_student:        user.is_student,
      faculty_interest:  user.faculty_interest,
      academic_level:    user.academic_level,
    };
  },

  signOut() {
    S.auth = null;
    localStorage.removeItem(STORAGE_TOKEN);
    Chat.reset();
    UI.updateAuthUI();
  },

  async tryAutoLogin() {
    const token = localStorage.getItem(STORAGE_TOKEN);
    if (!token) return;
    try {
      await Auth.loadUser(token);
      await Chat.loadHistory();
      UI.updateAuthUI();
    } catch (_) {
      localStorage.removeItem(STORAGE_TOKEN);
    }
  },

  openProfileModal() {
    if (!S.auth) return;
    document.getElementById('prof-phone').value       = S.auth.phone_number || '';
    document.getElementById('prof-address').value     = S.auth.home_address || '';
    document.getElementById('prof-birthday').value    = S.auth.birthday || '';
    document.getElementById('prof-campus').value      = S.auth.interested_campus || '';
    document.getElementById('prof-is-student').value  = S.auth.is_student ? 'true' : 'false';
    document.getElementById('prof-faculty').value     = S.auth.faculty_interest || '';
    document.getElementById('prof-academic-level').value = S.auth.academic_level || '';
    dom.profileError.textContent = '';
    dom.profileModal.classList.add('open');
  },

  closeProfileModal() {
    dom.profileModal.classList.remove('open');
  },

  async updateProfile(data) {
    dom.profileSaveBtn.disabled  = true;
    dom.profileError.textContent = '';
    try {
      const updatedUser = await apiFetch('/auth/profile', {
        method: 'PATCH',
        body:   JSON.stringify(data),
      });
      S.auth = { ...S.auth, ...updatedUser };
      UI.updateAuthUI();
      Auth.closeProfileModal();
    } catch (e) {
      dom.profileError.textContent = e.message;
    } finally {
      dom.profileSaveBtn.disabled = false;
    }
  },
};

// ================================================================
// FILE ATTACHMENT MODULE
// ================================================================
const Attach = {
  /** Show the file chip inside the input-inner pill, above the textarea row. */
  showChip(file) {
    dom.attachPreview.innerHTML = '';
    window.extractedTranscriptContext = null;

    // Wrapper: position:relative so the X button anchors to it
    const wrapper = document.createElement('div');
    wrapper.id = 'attach-wrapper';
    wrapper.style.cssText = 'position:relative;display:inline-block;flex-shrink:0;';

    if (file.type.startsWith('image/')) {
      const url = URL.createObjectURL(file);
      const img = document.createElement('img');
      img.src   = url;
      img.title = file.name;
      img.alt   = file.name;
      img.style.cssText = 'width:64px;height:64px;object-fit:cover;border-radius:10px;display:block;';
      wrapper.appendChild(img);
    } else {
      // PDF / other file — icon chip
      const chip = document.createElement('div');
      chip.title = file.name;
      chip.style.cssText = 'width:64px;height:64px;border-radius:10px;background:rgba(255,255,255,0.1);display:flex;flex-direction:column;align-items:center;justify-content:center;gap:4px;';
      chip.innerHTML = `<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline></svg><span style="font-size:0.6rem;color:rgba(255,255,255,0.7);text-align:center;padding:0 4px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:60px;">${escapeHtml(file.name)}</span>`;
      wrapper.appendChild(chip);
    }

    // X button — anchored to top-right of the 64×64 wrapper
    const xBtn = document.createElement('button');
    xBtn.id = 'chip-remove-btn';
    xBtn.title = 'Remove attachment';
    xBtn.textContent = '\u2715';
    xBtn.style.cssText = 'position:absolute;top:-8px;right:-8px;width:20px;height:20px;border-radius:50%;background:#ff6b6b;color:#fff;border:none;cursor:pointer;font-size:0.65rem;font-weight:bold;display:flex;align-items:center;justify-content:center;padding:0;z-index:10;line-height:1;';
    xBtn.addEventListener('click', () => Attach.clear());
    wrapper.appendChild(xBtn);

    dom.attachPreview.appendChild(wrapper);

    // Push textarea down so it starts below the thumbnail
    dom.chatInput.style.paddingTop = '4px';
  },

  clear() {
    S.attachedFile    = null;
    S.attachedContext = null;
    window.extractedTranscriptContext = null;
    dom.attachPreview.innerHTML = '';
    dom.fileInput.value         = '';
    dom.attachBtn.style.color   = '';
    dom.attachBtn.style.filter  = '';
    dom.chatInput.style.paddingTop = '';
    Chat.updateSendBtn();
  },

  /** Upload the selected file to POST /api/chat/upload and return extracted context */
  async upload(file) {
    if (!S.auth) {
      showToast('\u26a0\ufe0f Please sign in to upload a transcript.', 3500);
      return null;
    }

    const formData = new FormData();
    formData.append('file', file);

    try {
      const res = await fetch(API.CHAT_UPLOAD, {
        method:  'POST',
        headers: { Authorization: `Bearer ${S.auth.token}` },
        body:    formData,
      });

      if (!res.ok) {
        let msg = `Upload failed (HTTP ${res.status})`;
        try { const j = await res.json(); msg = j.detail || msg; } catch (_) {}
        showToast(`\u26a0\ufe0f ${msg}`, 4000);
        Attach.clear();
        return null;
      }

      const data = await res.json();
      return data.extracted_grades;
    } catch (e) {
      showToast(`\u26a0\ufe0f Upload error: ${e.message}`, 4000);
      Attach.clear();
      return null;
    }
  },
};

// ================================================================
// CHAT MODULE
// ================================================================
const Chat = {

  async loadSession(id) {
    if (!S.auth) return;
    try {
      const messages = await apiFetch(API.SESSION_DETAIL(id));
      Chat.reset(true);
      S.sessionId = id;
      UI.renderSidebarSessions();
      if (!messages || messages.length === 0) return;

      Chat.transitionToChatting();
      for (const item of messages) {
        Chat.appendMessage(item.role === 'user' ? 'user' : 'assistant', item.content, false);
      }
      Chat.scrollToBottom();
    } catch (e) {
      console.error('Failed to load session', e);
    }
  },

  /** Load and render the student's full linear history from the DB. */
  async loadHistory() {
    // History loading is now driven by selecting a session in the sidebar.
    // For auto-login we just render the sidebar.
    UI.renderSidebarSessions();
  },

  reset(keepSession = false) {
    S.mode             = 'landing';
    if (!keepSession) S.sessionId = null;
    S.renderedMessages = [];
    dom.messagesInner.innerHTML = '';
    dom.landingView.classList.remove('hidden');
    dom.chatView.classList.remove('visible');
    dom.inputSection.className = 'state-landing';
    dom.chatInput.value        = '';
    dom.chatInput.style.height = 'auto';
    Chat.updateSendBtn();
    Chat.restoreLandingSuggestions();
    Attach.clear();
    if (!keepSession) UI.renderSidebarSessions();
  },

  restoreLandingSuggestions() {
    dom.suggestionsContainer.innerHTML = `
      <button class="suggestion-bubble">What degrees are offered?</button>
      <button class="suggestion-bubble">How do I apply for admission?</button>
      <button class="suggestion-bubble">Tell me about campus facilities.</button>
    `;
    dom.suggestionsContainer.classList.remove('hidden');
    dom.suggestionsContainer.querySelectorAll('.suggestion-bubble').forEach(btn => {
      btn.addEventListener('click', () => { dom.chatInput.value = btn.textContent; Chat.send(); });
    });
  },

  transitionToChatting() {
    if (S.mode === 'chatting') return;
    S.mode = 'chatting';
    dom.inputSection.className = 'state-chatting';
    dom.landingView.classList.add('hidden');
    dom.chatView.classList.add('visible');
    if (dom.avatarContainer) dom.avatarContainer.classList.remove('landing');
    requestAnimationFrame(() => Chat.scrollToBottom());
  },

  updateSendBtn() {
    if (S.isThinking) {
      dom.sendBtn.disabled = false;
      dom.sendBtn.classList.add('stop-active');
      dom.sendBtn.title    = 'Stop generating';
      dom.sendBtn.innerHTML = `<svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor"><rect x="4" y="4" width="16" height="16" rx="2"/></svg>`;
      dom.chatInput.classList.add('generating');
    } else {
      const hasText = dom.chatInput.value.trim().length > 0 || S.attachedFile !== null || S.attachedContext !== null;
      dom.sendBtn.disabled = !hasText;
      dom.sendBtn.classList.remove('stop-active');
      dom.sendBtn.title    = 'Send';
      dom.sendBtn.innerHTML = `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><line x1="12" y1="19" x2="12" y2="5"/><polyline points="5 12 12 5 19 12"/></svg>`;
      dom.chatInput.classList.remove('generating');
    }
  },

  stopGeneration() {
    if (S.currentAbortController) {
      S.currentAbortController.abort();
      S.currentAbortController = null;
    }
  },

  async send() {
    const question = dom.chatInput.value.trim();
    if ((!question && !S.attachedFile) || S.isThinking) return;

    dom.chatInput.value        = '';
    dom.chatInput.style.height = 'auto';
    Chat.updateSendBtn();
    dom.suggestionsContainer.classList.add('hidden');
    dom.suggestionsContainer.innerHTML = '';

    const historyTuples = Chat._buildHistoryTuples();
    await Chat._sendMessage(question, historyTuples);
  },

  async submitEdit(msgIdx, newContent) {
    const removed = S.renderedMessages.splice(msgIdx);
    removed.forEach(entry => entry.rowEl.remove());
    const historyTuples = Chat._buildHistoryTuples();
    await Chat._sendMessage(newContent, historyTuples);
  },

  async _sendMessage(question, historyTuples) {
    if ((!question && !S.attachedFile) || S.isThinking) return;

    // Guest limit
    if (!S.auth) {
      const userCount = S.renderedMessages.filter(m => m.role === 'user').length;
      if (userCount >= GUEST_MSG_LIMIT) {
        Chat.appendMessage('assistant', '⚠️ You\'ve reached the guest message limit. Please sign in to continue.', false);
        return;
      }
    }

    Chat.transitionToChatting();
    // Pass the raw File object so appendMessage can embed the thumbnail
    Chat.appendMessage('user', question || '', true, S.attachedFile);

    S.isThinking             = true;
    S.currentAbortController = new AbortController();
    Chat.updateSendBtn();

    let botRow       = Chat._createStreamingBubble();
    let bubbleContent = botRow.querySelector('.bot-bubble-content');
    let cursor        = botRow.querySelector('.blinking-cursor');

    if (S.isAvatarMode) {
      dom.avatarSubtitles.textContent = 'Let me think about that\u2026';
      setAvatarStatus('thinking');
    }

    if (S.attachedFile) {
      bubbleContent.innerHTML = '<i>Uploading document...</i>';
      const extractedGrades = await Attach.upload(S.attachedFile);
      if (extractedGrades) {
        S.attachedContext = extractedGrades;
      } else {
        cursor.remove();
        bubbleContent.innerHTML = '<span style="color:#ff6b6b;">Failed to process document.</span>';
        S.isThinking = false;
        Chat.updateSendBtn();
        return;
      }
      bubbleContent.innerHTML = ''; // clear scanning text
    }

    // Build SSE request payload
    const historyPayload = [];
    for (const [h, a] of historyTuples) {
      historyPayload.push({ role: 'user',      content: h });
      historyPayload.push({ role: 'assistant', content: a });
    }
    const body = {
      question:         question || 'Evaluate my transcript',
      session_id:       S.sessionId,
      history:          S.auth ? null : historyPayload,
      avatar_mode:      S.isAvatarMode,
      attached_context: S.attachedContext || null,
    };

    // Clear attachment now — context is embedded in the payload
    if (S.attachedContext) {
      Attach.clear();
    }

    const headers = { 'Content-Type': 'application/json' };
    if (S.auth?.token) headers['Authorization'] = `Bearer ${S.auth.token}`;

    let rawText    = '';
    let streamError = false;
    let aborted    = false;

    try {
      const res = await fetch(API.CHAT_STREAM, {
        method:  'POST',
        headers,
        body:    JSON.stringify(body),
        signal:  S.currentAbortController.signal,
      });

      if (!res.ok) {
        let msg = `HTTP ${res.status}`;
        try { const j = await res.json(); msg = j.detail || msg; } catch (_) {}
        throw new Error(msg);
      }

      const reader  = res.body.getReader();
      const decoder = new TextDecoder();
      let   buffer  = '';

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop();

        for (const line of lines) {
          if (!line.startsWith('data: ')) continue;
          const payload = line.slice(6);

          if (payload.startsWith('[DONE]')) {
            try {
              const meta = JSON.parse(payload.slice(6).trim());
              if (meta.session_id && S.sessionId !== meta.session_id) {
                S.sessionId = meta.session_id;
                UI.renderSidebarSessions();
              }
            } catch(e) {}
            break;
          }
          if (payload.startsWith('[ERROR]')) {
            rawText     = `⚠️ ${payload.slice(8)}`;
            streamError = true;
            break;
          }

          const token = payload.replace(/\\n/g, '\n');
          rawText += token;

          if (cursor.classList.contains('hidden')) cursor.classList.remove('hidden');

          let displayStr = rawText;
          const sugIdx   = displayStr.indexOf('||SUGGESTIONS||');
          if (sugIdx !== -1) displayStr = displayStr.substring(0, sugIdx);
          
          if (!displayStr.trim() && sugIdx !== -1) {
            displayStr = "I've reviewed your request. Here are some relevant suggestions for you:";
          }

          bubbleContent.innerHTML = formatBotMessage(displayStr);
          Chat.scrollToBottom();

          if (S.isAvatarMode) dom.avatarSubtitles.textContent = displayStr;
        }
        if (streamError) break;
      }

    } catch (e) {
      if (e.name === 'AbortError') {
        aborted = true;
      } else {
        rawText     = `⚠️ Network error: ${e.message}`;
        streamError = true;
      }
    }

    // Parse suggestions
    const sugIdx = rawText.indexOf('||SUGGESTIONS||');
    if (sugIdx !== -1) {
      let jsonStr = rawText.substring(sugIdx + 15).trim();
      rawText     = rawText.substring(0, sugIdx).trim();
      try {
        jsonStr = jsonStr.replace(/^```(?:json)?\s*/i, '').replace(/\s*```[\s\S]*$/i, '').trim();
        const arrStart = jsonStr.indexOf('[');
        const arrEnd   = jsonStr.lastIndexOf(']');
        if (arrStart !== -1 && arrEnd !== -1) jsonStr = jsonStr.substring(arrStart, arrEnd + 1);
        const parsed = JSON.parse(jsonStr);
        if (parsed && parsed.length > 0) {
          dom.suggestionsContainer.innerHTML = '';
          parsed.forEach(s => {
            const btn = document.createElement('button');
            btn.className = 'suggestion-bubble';
            btn.textContent = s;
            btn.onclick = () => { dom.chatInput.value = s; Chat.send(); };
            dom.suggestionsContainer.appendChild(btn);
          });
          dom.suggestionsContainer.classList.remove('hidden');
        }
      } catch (err) {
        console.error('[TARUMT Bot] Suggestion parse error:', err);
      }
    }

    // Final bubble render
    if (rawText) {
      bubbleContent.innerHTML = formatBotMessage(rawText) +
        (aborted ? '<p style="margin-top:8px;opacity:0.5;font-size:13px;">⏹ Generation stopped.</p>' : '');
    } else if (aborted) {
      bubbleContent.innerHTML = '<p style="opacity:0.5;font-size:13px;">⏹ Generation stopped.</p>';
    }
    cursor.classList.add('hidden');

    if (rawText && !aborted) addListenButtonToMessage(bubbleContent.parentElement, rawText);
    Chat.scrollToBottom();

    if (S.isAvatarMode) {
      if (rawText && !aborted) speakAIResponse(rawText);
      else if (aborted) { dom.avatarSubtitles.textContent = '⏹ Stopped.'; }
    }

    if (botRow) S.renderedMessages.push({ role: 'assistant', content: rawText, rowEl: botRow });

    S.isThinking             = false;
    S.currentAbortController = null;
    Chat.updateSendBtn();
    dom.chatInput.focus();
  },

  appendMessage(role, content, animate = true, imageFile = null) {
    const isUser = role === 'user';
    const msgIdx = S.renderedMessages.length;
    const row    = document.createElement('div');
    row.className = `msg-row ${isUser ? 'user-row' : 'bot-row'}`;
    if (!animate) row.style.animation = 'none';

    let displayContent = content;

    if (!isUser) {
      const sugIdx = displayContent.indexOf('||SUGGESTIONS||');
      if (sugIdx !== -1) {
        let jsonStr = displayContent.substring(sugIdx + 15).trim();
        displayContent = displayContent.substring(0, sugIdx).trim();
        try {
          jsonStr = jsonStr.replace(/^```(?:json)?\s*/i, '').replace(/\s*```[\s\S]*$/i, '').trim();
          const arrStart = jsonStr.indexOf('[');
          const arrEnd   = jsonStr.lastIndexOf(']');
          if (arrStart !== -1 && arrEnd !== -1) jsonStr = jsonStr.substring(arrStart, arrEnd + 1);
          const parsed = JSON.parse(jsonStr);
          if (parsed && parsed.length > 0) {
            dom.suggestionsContainer.innerHTML = '';
            parsed.forEach(s => {
              const btn = document.createElement('button');
              btn.className = 'suggestion-bubble';
              btn.textContent = s;
              btn.onclick = () => { dom.chatInput.value = s; Chat.send(); };
              dom.suggestionsContainer.appendChild(btn);
            });
            dom.suggestionsContainer.classList.remove('hidden');
          }
        } catch (err) {
          console.error('[TARUMT Bot] Suggestion parse error in history:', err);
        }
      }
    }

    if (isUser) {
      const pencilSvg = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/>
        <path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/>
      </svg>`;

      const bubble = document.createElement('div');
      bubble.className = 'msg-bubble user-bubble';
      // Flexbox column: image stacks on top, text below
      bubble.style.cssText = 'display:flex;flex-direction:column;align-items:flex-start;gap:8px;';

      // Embed image at the very top of the bubble
      if (imageFile && imageFile.type.startsWith('image/')) {
        const imgUrl = URL.createObjectURL(imageFile);
        const img = document.createElement('img');
        img.src   = imgUrl;
        img.title = imageFile.name;
        img.alt   = imageFile.name;
        img.style.cssText = 'width:200px;height:auto;max-height:200px;object-fit:cover;border-radius:10px;display:block;';
        bubble.appendChild(img);
      } else if (imageFile) {
        // Non-image file (PDF etc.) — file chip at top
        const chip = document.createElement('div');
        chip.title = imageFile.name;
        chip.style.cssText = 'display:flex;align-items:center;gap:6px;background:rgba(255,255,255,0.1);border-radius:8px;padding:8px 12px;font-size:0.8rem;max-width:200px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;';
        chip.innerHTML = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline></svg><span>${escapeHtml(imageFile.name)}</span>`;
        bubble.appendChild(chip);
      }

      if (displayContent) {
        const textSpan = document.createElement('span');
        textSpan.textContent = displayContent;
        bubble.appendChild(textSpan);
      }

      const editBtn = document.createElement('button');
      editBtn.className = 'edit-btn';
      editBtn.title = 'Edit message';
      editBtn.innerHTML = pencilSvg;
      editBtn.addEventListener('click', () => Chat.enterEditMode(msgIdx));

      row.appendChild(editBtn);
      row.appendChild(bubble);
    } else {
      row.innerHTML = `<div class="msg-bubble bot-bubble">${formatBotMessage(displayContent)}</div>`;
    }

    dom.messagesInner.appendChild(row);
    S.renderedMessages.push({ role, content, rowEl: row });
    Chat.scrollToBottom();
  },

  enterEditMode(msgIdx) {
    const entry = S.renderedMessages[msgIdx];
    if (!entry || entry.role !== 'user' || S.isThinking) return;
    const bubble          = entry.rowEl.querySelector('.user-bubble');
    const originalContent = entry.content;

    bubble.innerHTML = `
      <div class="edit-wrapper">
        <textarea class="edit-textarea" rows="1">${escapeHtml(originalContent)}</textarea>
        <div class="edit-actions">
          <button class="edit-cancel-btn">Cancel</button>
          <button class="edit-save-btn">Save &amp; Resend</button>
        </div>
      </div>`;

    const textarea = bubble.querySelector('.edit-textarea');
    autoResizeTextarea(textarea);
    textarea.addEventListener('input', () => autoResizeTextarea(textarea));
    textarea.focus();
    textarea.setSelectionRange(textarea.value.length, textarea.value.length);

    bubble.querySelector('.edit-cancel-btn').addEventListener('click', () => Chat.exitEditMode(msgIdx, originalContent));
    bubble.querySelector('.edit-save-btn').addEventListener('click', () => {
      const val = textarea.value.trim();
      if (val) Chat.submitEdit(msgIdx, val);
    });
    textarea.addEventListener('keydown', e => {
      if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); const val = textarea.value.trim(); if (val) Chat.submitEdit(msgIdx, val); }
      if (e.key === 'Escape') Chat.exitEditMode(msgIdx, originalContent);
    });
  },

  exitEditMode(msgIdx, originalContent) {
    const entry = S.renderedMessages[msgIdx];
    if (!entry) return;
    entry.rowEl.querySelector('.user-bubble').innerHTML = escapeHtml(originalContent);
  },

  _createStreamingBubble() {
    const row = document.createElement('div');
    row.className = 'msg-row bot-row';
    row.innerHTML = `
      <div class="msg-bubble bot-bubble bot-message-container flex items-end">
        <div class="bot-text bot-bubble-content prose prose-invert" style="min-width: 0; flex: 1;">
          <div class="typing-indicator">
            <div class="typing-dot"></div>
            <div class="typing-dot"></div>
            <div class="typing-dot"></div>
          </div>
        </div>
        <span class="blinking-cursor hidden"></span>
      </div>`;
    dom.messagesInner.appendChild(row);
    Chat.scrollToBottom();
    return row;
  },

  scrollToBottom() {
    dom.messagesContainer.scrollTop = dom.messagesContainer.scrollHeight;
  },

  _buildHistoryTuples() {
    const tuples     = [];
    let pendingHuman = null;
    for (const m of S.renderedMessages) {
      if (m.role === 'user') {
        pendingHuman = m.content;
      } else if (m.role === 'assistant' && pendingHuman !== null) {
        tuples.push([pendingHuman, m.content]);
        pendingHuman = null;
      }
    }
    return tuples;
  },
};

// ================================================================
// ADMIN MODULE
// ================================================================
const Admin = {
  open() {
    dom.adminOverlay.classList.add('open');
    Admin.loadStats();
    Admin.loadUsers();
  },

  close() {
    dom.adminOverlay.classList.remove('open');
    if (S.adminPollTimer) { clearInterval(S.adminPollTimer); S.adminPollTimer = null; }
  },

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
        <tr>
          <td>${escapeHtml(u.student_id)}</td>
          <td>${escapeHtml(u.student_name)}</td>
          <td><span class="role-badge ${u.is_admin ? 'admin' : 'user'}">${u.is_admin ? 'Admin' : 'Student'}</span></td>
          <td>${u.message_count}</td>
          <td>${new Date(u.created_at).toLocaleDateString()}</td>
        </tr>`).join('');
    } catch (_) {}
  },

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

  // ── Chat Analytics ──────────────────────────────────────────────

  async analyzeConversations() {
    const promptEl  = document.getElementById('analytics-prompt');
    const resultEl  = document.getElementById('analytics-result');
    const analyzeBtn = document.getElementById('analytics-analyze-btn');
    if (!promptEl || !resultEl || !analyzeBtn) return;

    const prompt = promptEl.value.trim();
    if (!prompt) {
      resultEl.innerHTML = '<p style="color:#f87171;">Please enter an analysis prompt.</p>';
      return;
    }

    analyzeBtn.disabled = true;
    analyzeBtn.textContent = 'Analysing…';
    resultEl.innerHTML = '<div class="analytics-loading"><span class="typing-dot"></span><span class="typing-dot"></span><span class="typing-dot"></span></div>';

    try {
      const data = await apiFetch(API.ADMIN_ANALYZE, {
        method: 'POST',
        body: JSON.stringify({ prompt }),
      });
      resultEl.innerHTML = formatBotMessage(data.result || 'No result returned.');
    } catch (e) {
      resultEl.innerHTML = `<p style="color:#f87171;">Error: ${escapeHtml(e.message)}</p>`;
    } finally {
      analyzeBtn.disabled = false;
      analyzeBtn.textContent = 'Analyse';
    }
  },

  async exportConversations() {
    const exportBtn = document.getElementById('analytics-export-btn');
    if (exportBtn) { exportBtn.disabled = true; exportBtn.textContent = 'Loading…'; }
    try {
      const convos = await apiFetch(API.ADMIN_CONVOS);
      if (!convos || convos.length === 0) {
        showToast('No student conversations to export.');
        return;
      }
      let text = `TAR UMT Bot — Conversation Export\nGenerated: ${new Date().toLocaleString()}\n${'='.repeat(60)}\n\n`;
      convos.forEach(c => {
        text += `Student: ${c.student_name} (${c.student_id})\n${'-'.repeat(40)}\n`;
        c.messages.forEach(m => {
          const ts  = new Date(m.timestamp).toLocaleString();
          const who = m.role === 'user' ? 'STUDENT' : 'BOT';
          // Strip ||SUGGESTIONS|| block from exported bot messages
          const content = m.content.replace(/\|\|SUGGESTIONS\|\|.*$/s, '').trim();
          text += `[${ts}] ${who}:\n${content}\n\n`;
        });
        text += '\n';
      });
      const blob = new Blob([text], { type: 'text/plain' });
      const url  = URL.createObjectURL(blob);
      const a    = document.createElement('a');
      a.href     = url;
      a.download = `tarumt_conversations_${new Date().toISOString().slice(0,10)}.txt`;
      a.click();
      URL.revokeObjectURL(url);
      showToast(`✅ Exported ${convos.length} student conversation(s).`);
    } catch (e) {
      showToast(`Export failed: ${e.message}`);
    } finally {
      if (exportBtn) { exportBtn.disabled = false; exportBtn.textContent = 'Export Conversations'; }
    }
  },
};


// ================================================================
// UI HELPERS
// ================================================================
const UI = {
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

// ================================================================
// UTILITIES
// ================================================================
function escapeHtml(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g,  '&amp;')
    .replace(/</g,  '&lt;')
    .replace(/>/g,  '&gt;')
    .replace(/"/g,  '&quot;');
}

function formatBotMessage(text) {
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

function autoResizeTextarea(el) {
  el.style.height = 'auto';
  el.style.height = Math.min(el.scrollHeight, 180) + 'px';
}

function showToast(message, duration = 4000) {
  const existing = document.querySelector('.transcript-toast');
  if (existing) existing.remove();
  const toast = document.createElement('div');
  toast.className   = 'transcript-toast';
  toast.innerHTML   = message;
  document.body.appendChild(toast);
  setTimeout(() => { toast.style.opacity = '0'; toast.style.transition = 'opacity .4s'; setTimeout(() => toast.remove(), 400); }, duration);
}

// ================================================================
// EVENT BINDINGS
// ================================================================
function bindEvents() {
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

  // Admin
  dom.adminBtn.addEventListener('click',      Admin.open.bind(Admin));
  dom.adminCloseBtn.addEventListener('click', Admin.close.bind(Admin));
  dom.adminOverlay.addEventListener('click',  e => { if (e.target === dom.adminOverlay) Admin.close(); });
  dom.reindexBtn.addEventListener('click',    Admin.triggerReindex.bind(Admin));

  // Admin analytics — buttons are inside the admin panel HTML
  document.addEventListener('click', e => {
    if (e.target && e.target.id === 'analytics-analyze-btn') Admin.analyzeConversations();
    if (e.target && e.target.id === 'analytics-export-btn')  Admin.exportConversations();
  });
  document.addEventListener('keydown', e => {
    if (e.ctrlKey && e.key === 'Enter') {
      const el = document.getElementById('analytics-prompt');
      if (el && document.activeElement === el) Admin.analyzeConversations();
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
    S.attachedFile = file;
    Attach.showChip(file);
    Chat.updateSendBtn();
  });

  // Keyboard shortcuts
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') {
      Auth.closeModal();
      Auth.closeProfileModal();
      Admin.close();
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

// ================================================================
// INIT
// ================================================================
async function init() {
  bindEvents();
  if (!S.sidebarOpen) dom.sidebar.classList.add('collapsed');
  await Auth.tryAutoLogin();
  UI.updateAuthUI();
}

document.addEventListener('DOMContentLoaded', init);
