/**
 * static/modules/dashboard.js
 * ----------------------------
 * Student At-a-Glance Dashboard module.
 * Renders a student's academic status, financial info, and enrolled
 * subjects into #student-dashboard-view upon successful authentication.
 */

// Faculty code → full name mapping for display
const FACULTY_NAMES = {
  FOCS: 'Faculty of Computing & Information Technology',
  FSSH: 'Faculty of Social Science & Humanities',
  FOET: 'Faculty of Engineering & Technology',
  FOBE: 'Faculty of Built Environment',
  FCCI: 'Faculty of Communication, Culture & Creative Industries',
  FAFB: 'Faculty of Accountancy, Finance & Business',
};

/**
 * Safely parses a JSON string array/object.
 * Returns an empty array on any failure.
 */
function safeParse(jsonStr) {
  if (!jsonStr) return [];
  try {
    const parsed = JSON.parse(jsonStr);
    return Array.isArray(parsed) ? parsed : [parsed];
  } catch (_) {
    // Fallback: treat comma-separated plain text as array
    return jsonStr.split(',').map(s => s.trim()).filter(Boolean);
  }
}

/**
 * Formats a RM float value as a Malaysian Ringgit string.
 */
function formatRM(amount) {
  const num = parseFloat(amount) || 0;
  return `RM ${num.toLocaleString('en-MY', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

/**
 * Returns a display-friendly ordinal for semester/year numbers.
 */
function ordinal(n) {
  const s = ['th', 'st', 'nd', 'rd'];
  const v = n % 100;
  return n + (s[(v - 20) % 10] || s[v] || s[0]);
}

export const StudentDashboard = {

  /**
   * Shows the dashboard view container.
   */
  show() {
    const view = document.getElementById('student-dashboard-view');
    if (view) {
      view.classList.add('open');
    }
  },

  /**
   * Hides the dashboard view container.
   */
  hide() {
    const view = document.getElementById('student-dashboard-view');
    if (view) {
      view.classList.remove('open');
    }
  },

  /**
   * Main render method. Targets each card's inner elements by ID
   * and injects computed HTML from the user profile object.
   *
   * @param {Object} user — the authenticated user object from S.auth
   */
  renderProfileData(user) {
    if (!user) return;

    // ── Card 1: Academic Status ──────────────────────────────────────────────
    this._setText('db-student-name',   user.student_name || '—');
    this._setText('db-student-id',     user.student_id   || '—');
    this._setText('db-academic-year',  user.academic_year
      ? `${ordinal(user.academic_year)} Year` : '—');
    this._setText('db-semester',       user.current_semester
      ? `Semester ${user.current_semester}` : '—');
    this._setText('db-academic-level', user.academic_level || '—');

    const facultyCode = user.faculty_interest || '';
    const facultyFull = FACULTY_NAMES[facultyCode] || facultyCode || '—';
    this._setText('db-faculty', facultyFull);
    this._setText('db-campus',  user.interested_campus || '—');

    // Student status badge
    const statusEl = document.getElementById('db-student-status');
    if (statusEl) {
      const isCurrent = user.is_student === true || user.is_student === 'true';
      statusEl.textContent  = isCurrent ? 'Current Student' : 'Prospective Student';
      statusEl.className    = 'db-status-pill ' + (isCurrent ? 'db-pill-info' : 'db-pill-neutral');
    }

    // ── Card 2: Financial Status ─────────────────────────────────────────────
    this._setText('db-semester-fees', formatRM(user.semester_fees));

    const feesBadge = document.getElementById('db-fees-status');
    if (feesBadge) {
      const outstanding = user.fees_outstanding === true || user.fees_outstanding === 'true';
      feesBadge.textContent = outstanding ? '⚠ Outstanding' : '✓ Fully Paid';
      feesBadge.className   = 'db-status-pill ' + (outstanding ? 'db-pill-danger' : 'db-pill-success');
    }

    // Fees history list
    const historyEl = document.getElementById('db-fees-history-list');
    if (historyEl) {
      const history = safeParse(user.fees_history);
      if (history.length === 0) {
        historyEl.innerHTML = '<li class="db-empty-row">No payment history available.</li>';
      } else {
        historyEl.innerHTML = history.map(entry => {
          if (typeof entry !== 'object' || entry === null) {
            return `<li class="db-history-item"><span class="db-history-label">${entry}</span></li>`;
          }
          const sem    = entry.semester || entry.sem || '—';
          const amt    = entry.amount   != null ? formatRM(entry.amount) : '—';
          const status = entry.status   || entry.paid_status || 'Unknown';
          const date   = entry.date     || entry.paid_date   || '';
          const isPaid = status.toLowerCase().includes('paid');
          return `
            <li class="db-history-item">
              <span class="db-history-label">${sem}</span>
              <span class="db-history-amount">${amt}</span>
              <span class="db-fee-pill ${isPaid ? 'db-pill-success-sm' : 'db-pill-danger-sm'}">${status}</span>
              ${date ? `<span class="db-history-date">${date}</span>` : ''}
            </li>`;
        }).join('');
      }
    }

    // ── Card 3: Enrolled Subjects ────────────────────────────────────────────
    const subjectsEl = document.getElementById('db-subjects-grid');
    if (subjectsEl) {
      const subjects = safeParse(user.current_subjects);
      if (subjects.length === 0) {
        subjectsEl.innerHTML = '<div class="db-empty-row">No enrolled subjects on record.</div>';
      } else {
        subjectsEl.innerHTML = subjects.map((subj, idx) => {
          const name = typeof subj === 'string' ? subj : (subj.name || subj.subject || JSON.stringify(subj));
          const code = typeof subj === 'object' && subj.code ? subj.code : '';
          return `
            <div class="db-subject-item">
              <span class="db-subject-index">${idx + 1}</span>
              <div class="db-subject-info">
                <span class="db-subject-name">${name}</span>
                ${code ? `<span class="db-subject-code">${code}</span>` : ''}
              </div>
            </div>`;
        }).join('');
      }
    }

    // Show the dashboard
    this.show();
  },

  /** Internal helper — safely sets textContent of a DOM element by ID. */
  _setText(id, value) {
    const el = document.getElementById(id);
    if (el) el.textContent = value;
  },
};
