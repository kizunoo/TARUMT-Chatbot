import { API, dom, S, STORAGE_TOKEN } from './state.js';
import { apiFetch } from './utils.js';
import { UI } from './ui.js';
import { Chat } from './chat.js';
import { Admin } from './admin.js';

export const Auth = {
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
      await Chat.loadHistory();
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
      // Academic & financial fields for the dashboard
      academic_year:     user.academic_year,
      current_semester:  user.current_semester,
      semester_fees:     user.semester_fees,
      fees_outstanding:  user.fees_outstanding,
      fees_history:      user.fees_history,
      current_subjects:  user.current_subjects,
    };
  },

  signOut() {
    S.auth = null;
    localStorage.removeItem(STORAGE_TOKEN);
    Chat.reset();
    UI.updateAuthUI();
    // Hide dashboard on sign-out
    if (window.StudentDashboard) window.StudentDashboard.hide();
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