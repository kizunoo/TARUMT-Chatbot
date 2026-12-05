import { API, dom, S, GUEST_MSG_LIMIT } from './state.js';
import { apiFetch, escapeHtml, formatBotMessage } from './utils.js';
import { UI } from './ui.js';
import { addListenButtonToMessage, speakAIResponse, setAvatarStatus } from './voice.js';
import { Auth } from './auth.js';

/**
 * ScanResults — Zero-Token Exam Result Scanner
 * Calls POST /api/v1/scan-results with a file upload.
 * Returns structured eligibility data from local OCR + database lookup.
 * No LLM / token usage involved.
 */
export const ScanResults = {

  /**
   * Upload a file to the zero-token scan endpoint and render the result
   * as a rich eligibility card directly in the chat.
   * @param {File} file
   * @param {boolean} appendUserBubble - whether to create the user's bubble (false if already created by Chat.send)
   */
  async scanAndEvaluate(file, appendUserBubble = true) {
    if (appendUserBubble) {
      // Show the user's file bubble immediately
      Chat.transitionToChatting();
      Chat.appendMessage('user', '📄 Scan my exam results', true, file);
    }

    // Create a bot streaming bubble (shows spinner while scanning)
    const botRow        = Chat._createStreamingBubble();
    const bubbleContent = botRow.querySelector('.bot-bubble-content');
    const cursor        = botRow.querySelector('.blinking-cursor');

    bubbleContent.innerHTML = '<i style="opacity:0.7;">Scanning document...</i>';


    const formData = new FormData();
    formData.append('file', file);

    try {
      const res = await fetch(API.SCAN_RESULTS, {
        method: 'POST',
        body:   formData,
        // No Authorization header — endpoint is public
      });

      cursor.remove();

      if (!res.ok) {
        let errMsg = `Scan failed (HTTP ${res.status})`;
        try {
          const j = await res.json();
          errMsg  = j.detail || errMsg;
        } catch (_) {}

        bubbleContent.innerHTML = `
          <div style="color:#ff6b6b;display:flex;align-items:flex-start;gap:8px;">
            <span style="font-size:1.2rem;">⚠️</span>
            <div>
              <strong>Scan failed</strong><br/>
              <span style="opacity:0.8;">${escapeHtml(errMsg)}</span>
            </div>
          </div>`;
        Attach.clear();
        return;
      }

      const data = await res.json();
      ScanResults._renderEligibilityCard(bubbleContent, data);
      Attach.clear();

    } catch (e) {
      cursor.remove();
      bubbleContent.innerHTML = `
        <div style="color:#ff6b6b;">
          ⚠️ Network error during scan: ${escapeHtml(e.message)}
        </div>`;
      Attach.clear();
    }

    Chat.scrollToBottom();
  },

  /**
   * Render the eligibility card HTML from the API response data,
   * using the standard Markdown theme to match regular bot responses.
   * @param {HTMLElement} container
   * @param {Object} data — { extracted_grades, eligibility_report, filename }
   */
  _renderEligibilityCard(container, data) {
    const grades   = data.extracted_grades   || 'No grades detected.';
    const report   = data.eligibility_report || 'No eligibility data available.';
    
    let markdown = '';
    if (data.status === 'notice') {
      markdown = report;
    } else if (data.status === 'partial') {
      markdown = `**Scan Summary:**\n${grades}\n\n---\n\n${report}`;
    } else {
      markdown = `**Scan Complete**\n\n**Detected Grades:**\n${grades}\n\n---\n\n${report}`;
    }

    container.innerHTML = formatBotMessage(markdown);


    // Standard suggestion buttons
    const suggestions = [
      "Tell me more about these courses",
      "What are the scholarship requirements?"
    ];
    
    dom.suggestionsContainer.innerHTML = '';
    suggestions.forEach(s => {
      const btn = document.createElement('button');
      btn.className = 'suggestion-bubble';
      btn.textContent = s;
      btn.onclick = () => { dom.chatInput.value = s; Chat.send(); };
      dom.suggestionsContainer.appendChild(btn);
    });
    dom.suggestionsContainer.classList.remove('hidden');
  },
};


export const Attach = {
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

export const Chat = {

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
    // Restore sample exam slip grid when returning to landing
    if (window.TestImages) window.TestImages.show();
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
    // Hide sample exam slip grid when entering chat
    if (window.TestImages) window.TestImages.hide();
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

    // Check if the attached file should trigger the local zero-token scanner
    let isScanTarget = false;
    if (S.attachedFile) {
      const ext = S.attachedFile.name.split('.').pop().toLowerCase();
      isScanTarget = ['pdf', 'png', 'jpg', 'jpeg', 'webp', 'bmp', 'tiff', 'tif'].includes(ext);
    }

    Chat.transitionToChatting();
    // Pass the raw File object so appendMessage can embed the thumbnail.
    // Fall back to a default prompt if the user didn't type anything.
    const userText = question || (isScanTarget ? '📄 Scan my exam results' : '');
    Chat.appendMessage('user', userText, true, S.attachedFile);

    if (isScanTarget && !question) {
      // Pure zero-token flow: no LLM needed since there's no custom question
      const file = S.attachedFile;
      Attach.clear(); // reset so the same file can be re-selected
      Chat.updateSendBtn();
      ScanResults.scanAndEvaluate(file, false); // false = don't create another user bubble
      return;
    }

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
      let contextData = null;
      
      if (isScanTarget) {
        // Use local zero-token scanner to extract context for the LLM
        const formData = new FormData();
        formData.append('file', S.attachedFile);
        try {
          const res = await fetch(API.SCAN_RESULTS, { method: 'POST', body: formData });
          if (res.ok) {
            const data = await res.json();
            contextData = `Extracted Grades: ${data.extracted_grades}\n\nSystem Eligibility Report:\n${data.eligibility_report}\n\nRaw OCR Preview (For debugging):\n${data.raw_text_preview}`;
          }
        } catch(e) { console.error('Scan failed:', e); }
      } else {
        // Regular upload (vision flow)
        contextData = await Attach.upload(S.attachedFile);
      }

      if (contextData) {
        S.attachedContext = contextData;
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

      // ── RAF-throttled stream renderer ──────────────────────────────────────
      // Calling formatBotMessage (marked.parse) on every SSE token would force
      // a full markdown parse + innerHTML reflow at ~60–200 tokens/s, causing
      // severe browser jank. Instead we accumulate rawText freely and commit
      // to the DOM at most once per animation frame (~16 ms), which matches
      // the browser's own paint budget and eliminates redundant style recalcs.
      let _rafPending = false;

      function _scheduleRender(displayStr) {
        if (_rafPending) return;          // a frame is already scheduled
        _rafPending = true;
        requestAnimationFrame(() => {
          _rafPending = false;
          bubbleContent.innerHTML = formatBotMessage(displayStr);
          Chat.scrollToBottom();
          if (S.isAvatarMode) dom.avatarSubtitles.textContent = displayStr;
        });
      }
      // ──────────────────────────────────────────────────────────────────────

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

          // Schedule a throttled DOM write — at most one marked.parse() per frame
          _scheduleRender(displayStr);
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