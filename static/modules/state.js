export const API = {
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
  ADMIN_USER_CHATS: (studentId) => `/admin/users/${studentId}/chats`,
  // Zero-token local OCR scanner (no LLM usage)
  SCAN_RESULTS:  '/api/v1/scan-results',
  // Sample exam result images for quick testing
  TEST_IMAGES:   '/api/v1/test-images',
};



export const GUEST_MSG_LIMIT = 10;
export const STORAGE_TOKEN   = 'tarumt_token';

export const S = {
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

export const $ = id => document.getElementById(id);
export const dom = {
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