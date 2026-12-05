/**
 * static/modules/voice.js
 * -----------------------
 * Avatar Viseme / Blink State Machine + TTS integration.
 *
 * Architecture:
 *  - Two independent state variables drive all avatar images: `currentViseme` and `isBlinking`.
 *  - `updateAvatarImage()` is the SINGLE place that resolves the correct file path.
 *  - A background `startBlinkLoop()` runs continuously regardless of speaking state,
 *    overlaying blinks naturally on top of the current mouth viseme.
 *  - `setAvatarStatus('thinking')` holds eyes-closed / happy viseme until the stream starts.
 *  - `speakAIResponse()` uses `onboundary` events to drive per-word viseme switching,
 *    then falls back to a character-step timer as a secondary driver.
 */

import { dom, S } from './state.js';

// ─────────────────────────────────────────────────────────────────────────────
// Voice list
// ─────────────────────────────────────────────────────────────────────────────
const synth = window.speechSynthesis;
let availableVoices = [];

export function loadVoices() {
  availableVoices = synth.getVoices();
}
loadVoices();
if (synth.onvoiceschanged !== undefined) {
  synth.onvoiceschanged = loadVoices;
}

export function getPreferredVoice() {
  // Primary target: Microsoft Ryan - English (United Kingdom)
  let best = availableVoices.find(v => v.name === 'Microsoft Ryan - English (United Kingdom)');
  if (!best) best = availableVoices.find(v => v.name.includes('Ryan') && v.lang.startsWith('en'));
  // Fallbacks: en-GB voices, then any English voice
  if (!best) best = availableVoices.find(v => v.lang === 'en-GB');
  if (!best) best = availableVoices.find(v => v.lang.startsWith('en'));
  return best || availableVoices[0];
}

// ─────────────────────────────────────────────────────────────────────────────
// Viseme → filename suffix mapping
// Exact suffixes match the filenames in /static/images/.
// ─────────────────────────────────────────────────────────────────────────────
const VISEME_SUFFIXES = {
  'happy':             'happy',
  'a e i':             'a e i',
  'b m p':             'b m p',
  'c d g k n s t x y z': 'c d g k n s t x y z',
  'ch j sh':           'ch j sh',
  'ee':                'ee',
  'f v':               'f v',
  'l':                 'l',
  'o':                 'o',
  'q w oo':            'q w oo',
  'r':                 'r',
  'th':                'th',
};

// ─────────────────────────────────────────────────────────────────────────────
// § 1 — State variables & dynamic image resolver
// ─────────────────────────────────────────────────────────────────────────────
let currentViseme = 'happy';   // one of the keys in VISEME_SUFFIXES
let isBlinking    = false;
let _isThinking   = false;     // true while avatar_think.png must be shown

/**
 * Resolves the correct image path from the two state variables and applies it
 * to dom.avatarCharacter. This is the single source of truth for the image.
 * Skipped while _isThinking so no async tail can overwrite avatar_think.png.
 */
function updateAvatarImage() {
  if (!dom.avatarCharacter || _isThinking) return;
  const suffix = VISEME_SUFFIXES[currentViseme] ?? VISEME_SUFFIXES.happy;
  const path = isBlinking
    ? `/static/images/avatar_blink_${suffix}.png`
    : `/static/images/avatar_${suffix}.png`;
  if (dom.avatarCharacter.src !== path) dom.avatarCharacter.src = path;
}

// ─────────────────────────────────────────────────────────────────────────────
// § 1b — Idle animation cycle (sequential 3-phase loop while avatar is idle)
//
//  Phase 1:  5 s  — normal happy + natural blink loop
//  Phase 2:  5 s  — whistle animation (8 frames @ 4 fps), then finish
//  Phase 3: 10 s  — sitting pose, blinking every 3–5 s
//  → stand up, reset, repeat from Phase 1
//
// The entire cycle is cancelled the moment the avatar starts speaking/thinking.
// ─────────────────────────────────────────────────────────────────────────────

// Whistle frames (Phase 2)
const WHISTLE_FRAMES = [
  '/static/images/idle/avatar_blink_whistle_1.png',
  '/static/images/idle/avatar_blink_whistle_2.png',
  '/static/images/idle/avatar_blink_whistle_3.png',
  '/static/images/idle/avatar_blink_whistle_4.png',
  '/static/images/idle/avatar_blink_whistle_5.png',
  '/static/images/idle/avatar_blink_whistle_6.png',
  '/static/images/idle/avatar_blink_whistle_7.png',
  '/static/images/idle/avatar_blink_whistle_8.png',
];
const WHISTLE_FPS    = 4;
const WHISTLE_MS     = 1000 / WHISTLE_FPS; // 250 ms per frame

// Sit images (Phase 3)
const SIT_OPEN  = '/static/images/idle/avatar_sit_1.png';
const SIT_BLINK = '/static/images/idle/avatar_sit_blink.png';

// Cycle timings
const PHASE1_MS = 5_000;   // 5 s  — happy idle before whistle
const PHASE2_MS = 5_000;   // 5 s  — time window for whistle (frames fill ~2 s, rest is pause)
const PHASE3_MS = 4_000;   // 4 s — sitting duration
const SIT_BLINK_MIN = 3_000; // minimum ms between sit-blinks
const SIT_BLINK_MAX = 5_000; // maximum ms between sit-blinks

let _idleCycleTimer  = null;  // handle for the Phase-1 delay timer
let _idleAnimActive  = false; // true while a cycle is running (guard against re-entry)

/** Starts the idle animation cycle from Phase 1. Safe to call multiple times. */
function _startIdleAnimLoop() {
  if (_idleAnimActive || _idleCycleTimer !== null) return;
  // Kick off Phase 1 after 5 seconds of normal idle
  _idleCycleTimer = setTimeout(_runIdleCycle, PHASE1_MS);
}

/** Cancels the entire idle cycle immediately and aborts any in-progress phase. */
function _stopIdleAnimLoop() {
  if (_idleCycleTimer !== null) {
    clearTimeout(_idleCycleTimer);
    _idleCycleTimer = null;
  }
  _idleAnimActive = false;
}

/**
 * Runs one full idle cycle (Phase 2 → Phase 3 → reset → schedule next Phase 1).
 * Bails out at every await if the avatar becomes busy.
 */
async function _runIdleCycle() {
  _idleCycleTimer = null;

  // Bail if no longer in ready/idle state
  if (!S.isAvatarMode || !dom.avatarCharacter || currentViseme !== 'happy') {
    // Don't reschedule — _startIdleAnimLoop() will be called again on next setAvatarStatus('ready')
    return;
  }

  _idleAnimActive = true;

  // ── Phase 2: Whistle animation ──────────────────────────────────────────────
  _stopBlinkLoop(); // suspend blink loop during frame animation

  for (const frameSrc of WHISTLE_FRAMES) {
    if (!_idleAnimActive) { _finishCycle(); return; }
    dom.avatarCharacter.src = frameSrc;
    await _sleep(WHISTLE_MS);
  }

  // Hold any remaining Phase-2 time (pad whistle to fill the full 5-s window)
  const whistleDuration = WHISTLE_FRAMES.length * WHISTLE_MS;
  const whistlePad      = PHASE2_MS - whistleDuration;
  if (whistlePad > 0) {
    // Return to happy while we wait out the rest of Phase 2
    if (_idleAnimActive && S.isAvatarMode && currentViseme === 'happy') {
      isBlinking = false;
      updateAvatarImage(); // avatar_happy.png
    }
    await _sleep(whistlePad);
  }

  if (!_idleAnimActive) { _finishCycle(); return; }

  // ── Phase 3: Sitting + blinking ─────────────────────────────────────────────
  if (!S.isAvatarMode || currentViseme !== 'happy') { _finishCycle(); return; }

  dom.avatarCharacter.src = SIT_OPEN;

  const phase3End = Date.now() + PHASE3_MS;
  while (_idleAnimActive && Date.now() < phase3End) {
    if (!S.isAvatarMode || currentViseme !== 'happy') { _finishCycle(); return; }

    // Wait a random interval then do a sit-blink
    const blinkDelay = SIT_BLINK_MIN + Math.random() * (SIT_BLINK_MAX - SIT_BLINK_MIN);
    const waitUntil  = Math.min(Date.now() + blinkDelay, phase3End);
    const waitFor    = waitUntil - Date.now();
    if (waitFor > 0) await _sleep(waitFor);

    if (!_idleAnimActive || !S.isAvatarMode || currentViseme !== 'happy') break;

    // Blink: close eyes for 150 ms, then re-open
    dom.avatarCharacter.src = SIT_BLINK;
    await _sleep(150);
    if (_idleAnimActive && S.isAvatarMode) dom.avatarCharacter.src = SIT_OPEN;
  }

  _finishCycle();
}

/**
 * Restores normal idle and schedules the next Phase-1 wait (5 s).
 * Called both on natural completion and on bailout.
 */
function _finishCycle() {
  _idleAnimActive = false;

  if (!S.isAvatarMode || !dom.avatarCharacter) return;

  // Stand up: restore happy image + blink loop
  if (currentViseme === 'happy') {
    isBlinking = false;
    updateAvatarImage(); // back to avatar_happy.png
    startBlinkLoop();
  }

  // Schedule the next cycle (Phase 1 countdown restarts)
  if (S.isAvatarMode && currentViseme === 'happy') {
    _idleCycleTimer = setTimeout(_runIdleCycle, PHASE1_MS);
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// § 2 — Independent Blink Loop (runs during both idle AND speaking)
// ─────────────────────────────────────────────────────────────────────────────
let _blinkLoopActive = false;
let _blinkTimeout    = null;

/**
 * Starts the autonomous blink loop. Safe to call multiple times — it is
 * idempotent and will not schedule duplicate loops.
 * The loop continues regardless of speaking state, overlaying blinks over
 * whatever mouth viseme is currently active.
 */
export function startBlinkLoop() {
  if (_blinkLoopActive) return;
  _blinkLoopActive = true;
  _scheduleBlink();
}

function _stopBlinkLoop() {
  _blinkLoopActive = false;
  clearTimeout(_blinkTimeout);
  _blinkTimeout = null;
}

function _scheduleBlink() {
  if (!_blinkLoopActive) return;
  const delay = Math.random() * 3000 + 3000; // 3–6 s
  _blinkTimeout = setTimeout(_executeBlink, delay);
}

async function _executeBlink() {
  if (!_blinkLoopActive || !dom.avatarCharacter || !S.isAvatarMode) {
    _scheduleBlink();
    return;
  }
  // Open → closed (blink) → open
  isBlinking = true;
  updateAvatarImage();
  await _sleep(150);
  isBlinking = false;
  if (!_isThinking) updateAvatarImage(); // guard: don't overwrite avatar_think.png
  _scheduleBlink();
}

// ─────────────────────────────────────────────────────────────────────────────
// § 3 — Thinking State
// ─────────────────────────────────────────────────────────────────────────────
/** Shows avatar_think.png — the dedicated thinking image. */
function _enterThinkingState() {
  currentViseme = 'happy';
  isBlinking    = false;
  _isThinking   = true;  // block all async tails from overwriting the image
  if (dom.avatarCharacter) dom.avatarCharacter.src = '/static/images/avatar_think.png';
}

// ─────────────────────────────────────────────────────────────────────────────
// § 4 — Speaking State & Phonetic Viseme Mapper
// ─────────────────────────────────────────────────────────────────────────────

/**
 * Maps a word (or character sequence) to a viseme key from VISEME_SUFFIXES.
 * Priority is given to digraphs before single-character rules.
 */
export function getVisemeForWord(word) {
  if (!word) return 'happy';
  const w = word.toLowerCase().replace(/[^a-z]/g, '');
  if (!w) return 'happy';

  // Digraph priority
  if (w.startsWith('th'))                                        return 'th';
  if (w.startsWith('ch') || w.startsWith('sh'))                  return 'ch j sh';
  if (w.includes('ee')   || w.includes('ea'))                    return 'ee';
  if (w.startsWith('wh') || w.startsWith('qu'))                  return 'q w oo';
  if (w.includes('ph'))                                           return 'f v';

  // Vowel patterns
  if (w.includes('oo')   || w.includes('ue')   || w.includes('ew')) return 'q w oo';
  if (w.includes('ou')   || w.includes('ow')   || w.includes('oa'))  return 'o';
  if (w.includes('ai')   || w.includes('ay')   || w.includes('ae'))  return 'a e i';

  // Single-char rules — checked against FIRST character
  const c = w[0];
  if (c === 'a' || c === 'e' || c === 'i')                       return 'a e i';
  if (c === 'b' || c === 'm' || c === 'p')                       return 'b m p';
  if (c === 'f' || c === 'v')                                     return 'f v';
  if (c === 'j')                                                  return 'ch j sh';
  if (c === 'l')                                                  return 'l';
  if (c === 'o')                                                  return 'o';
  if (c === 'q' || c === 'w' || c === 'u')                       return 'q w oo';
  if (c === 'r')                                                  return 'r';
  if (c === 'c' || c === 'd' || c === 'g' || c === 'k' ||
      c === 'n' || c === 's' || c === 't' || c === 'x' ||
      c === 'y' || c === 'z')                                     return 'c d g k n s t x y z';

  return 'happy';
}

// ─────────────────────────────────────────────────────────────────────────────
// § 5 — setViseme (low-level setter, blink-aware)
// ─────────────────────────────────────────────────────────────────────────────
let _mouthRelaxTimer = null;

/**
 * Sets the current mouth viseme and redraws, but only overwrites the image
 * if we are not mid-blink (blink overlay takes priority for 150 ms).
 */
export function setViseme(key) {
  currentViseme = (key in VISEME_SUFFIXES) ? key : 'happy';
  if (!isBlinking) updateAvatarImage();
}

// ─────────────────────────────────────────────────────────────────────────────
// § 6 — Avatar Status Controller
// ─────────────────────────────────────────────────────────────────────────────
export function setAvatarStatus(statusState) {
  const dot  = dom.avatarStatusDot;
  const text = dom.avatarStatusText;
  const ring = dom.avatarPulseRing;
  const img  = dom.avatarCharacter;
  if (!dot || !text) return;

  dot.className = 'avatar-status-dot' + (statusState !== 'ready' ? ' ' + statusState : '');

  if (statusState === 'ready') {
    text.textContent = 'Ready';
    if (ring) ring.classList.remove('active');
    if (img)  img.classList.remove('speaking');
    // Resume normal idle: relax mouth, let blink loop run freely
    _isThinking   = false;  // must clear before updateAvatarImage
    isBlinking    = false;
    currentViseme = 'happy';
    updateAvatarImage();
    startBlinkLoop();       // no-op if already running
    _startIdleAnimLoop();   // start / keep the 10-s idle animation cycle

  } else if (statusState === 'thinking') {
    text.textContent = 'Thinking…';
    if (ring) ring.classList.remove('active');
    if (img)  img.classList.remove('speaking');
    _stopIdleAnimLoop();    // cancel idle animation while thinking
    _enterThinkingState();
    // Keep blink loop suspended during thinking (eyes stay closed)
    _stopBlinkLoop();

  } else if (statusState === 'speaking') {
    text.textContent = 'Speaking';
    if (ring) ring.classList.add('active');
    if (img)  img.classList.add('speaking');
    _stopIdleAnimLoop();    // cancel idle animation while speaking
    // Eyes open, resume blink loop (blinks naturally overlay speaking visemes)
    _isThinking   = false;  // must clear before updateAvatarImage
    isBlinking    = false;
    currentViseme = 'happy';
    updateAvatarImage();
    startBlinkLoop();
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// § 7 — speakAIResponse (TTS + viseme driving)
// ─────────────────────────────────────────────────────────────────────────────

/**
 * Strips markdown formatting symbols so TTS doesn't read them aloud.
 * Handles: bold/italic (asterisks), headers (#), inline code, underscores,
 * strikethrough (~~), links, images, blockquotes, horizontal rules,
 * and the ||SUGGESTIONS|| block appended by the AI.
 */
function stripMarkdown(raw) {
  return raw
    // Remove ||SUGGESTIONS|| block entirely (AI follow-up prompts)
    .replace(/\|\|SUGGESTIONS\|\|[\s\S]*/gi, '')
    // Remove markdown images: ![alt](url)
    .replace(/!\[[^\]]*\]\([^)]*\)/g, '')
    // Replace markdown links with just the link text: [text](url) → text
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    // Remove ATX headings (# ## ### etc.)
    .replace(/^#{1,6}[ \t]+/gm, '')
    // Remove bold+italic: ***text*** or ___text___  (safe: no backreference)
    .replace(/\*{3}([^*]+)\*{3}/g, '$1')
    .replace(/_{3}([^_]+)_{3}/g, '$1')
    // Remove bold: **text** or __text__
    .replace(/\*{2}([^*]+)\*{2}/g, '$1')
    .replace(/_{2}([^_]+)_{2}/g, '$1')
    // Remove italic: *text* or _text_
    .replace(/\*([^*\n]+)\*/g, '$1')
    .replace(/_([^_\n]+)_/g, '$1')
    // Remove strikethrough: ~~text~~
    .replace(/~~([^~]+)~~/g, '$1')
    // Remove inline code: `code` or ```code```
    .replace(/`{3}[^`]*`{3}/g, '')
    .replace(/`[^`\n]*`/g, '')
    // Remove blockquote markers
    .replace(/^[ \t]*>[ \t]?/gm, '')
    // Remove horizontal rules (---, ***, ___) — simple fixed patterns
    .replace(/^[ \t]*[-*_]{3,}[ \t]*$/gm, '')
    // Remove any remaining lone asterisks, underscores, backticks
    .replace(/[*_`~]/g, '')
    // Collapse multiple blank lines
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}

export function speakAIResponse(text) {
  if (synth.speaking) synth.cancel();

  const cleanText = stripMarkdown(text);

  if (S.isAvatarMode && dom.avatarSubtitles) {
    dom.avatarSubtitles.textContent = cleanText;
  }
  if (!S.isAvatarMode) return;

  const utterance = new SpeechSynthesisUtterance(cleanText);
  utterance.voice  = getPreferredVoice();
  // Note: pitch is ignored by Microsoft neural voices (Ryan, Aria, etc.)
  // — they are pre-rendered server-side and don't honour this property.
  utterance.pitch  = 1.50;
  utterance.rate   = 1.13;  // +13%
  utterance.volume = 1.00;

  // Switch to speaking state immediately so the UI updates,
  // but hold the mouth at a neutral slightly-open pose (b m p)
  // without animating yet — animation starts when audio actually plays.
  setAvatarStatus('speaking');
  setViseme('b m p');

  // ── Timer-based viseme cycling fallback ──────────────────────────────────
  // onboundary often fires unreliably on neural voices (Microsoft Ryan, etc.).
  // This secondary timer cycles through phonetic visemes at word-rate speed
  // so the mouth always animates even when boundary events don't arrive.
  const SPEAKING_VISEMES = ['a e i', 'b m p', 'ee', 'o', 'f v', 'l', 'ch j sh', 'c d g k n s t x y z'];
  let _fallbackTimer = null;
  let _visemeIdx = 0;
  let _boundaryFired = false;

  function _cycleVisemeFallback() {
    if (!synth.speaking || !S.isAvatarMode) return;
    if (!_boundaryFired) {
      _visemeIdx = (_visemeIdx + 1) % SPEAKING_VISEMES.length;
      setViseme(SPEAKING_VISEMES[_visemeIdx]);
    }
    _fallbackTimer = setTimeout(_cycleVisemeFallback, 120);
  }

  // ── onstart: audio is actually playing NOW — begin animation ─────────────
  utterance.onstart = () => {
    if (!synth.speaking) return;
    setAvatarStatus('speaking');
    setViseme('b m p');
    // Kick off the fallback viseme cycle only now, aligned with real audio
    _fallbackTimer = setTimeout(_cycleVisemeFallback, 120);
  };

  // Primary driver: word-boundary events (charIndex is relative to cleanText)
  utterance.onboundary = (event) => {
    if (event.name !== 'word') return;
    _boundaryFired = true;
    clearTimeout(_mouthRelaxTimer);
    const slice = cleanText.slice(event.charIndex);
    const match = slice.match(/^([a-zA-Z0-9']+)/);
    if (match) {
      setViseme(getVisemeForWord(match[1]));
      _mouthRelaxTimer = setTimeout(() => {
        _boundaryFired = false;
        if (synth.speaking) setViseme('happy');
      }, 200);
    }
  };

  function _cleanup() {
    clearTimeout(_mouthRelaxTimer);
    clearTimeout(_fallbackTimer);
    _boundaryFired = false;
    setViseme('happy');
    setAvatarStatus('ready');
  }

  utterance.onend   = _cleanup;
  utterance.onerror = _cleanup;

  synth.speak(utterance);
}

// ─────────────────────────────────────────────────────────────────────────────
// § 8 — Listen-button helper (non-avatar mode)
// ─────────────────────────────────────────────────────────────────────────────
export function addListenButtonToMessage(messageContainer, textToRead) {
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
    const voice = getPreferredVoice();
    if (voice) utterance.voice = voice;
    utterance.pitch  = 1.50;
    utterance.rate   = 1.13;  // +13%
    utterance.volume = 1.00;
    utterance.onstart = () => listenBtn.classList.add('playing');
    utterance.onend   = () => listenBtn.classList.remove('playing');
    utterance.onerror = () => listenBtn.classList.remove('playing');
    synth.speak(utterance);
  });

  actionRow.appendChild(listenBtn);
  messageContainer.appendChild(actionRow);
}

// ─────────────────────────────────────────────────────────────────────────────
// § 9 — Avatar mode toggle / deactivation
// ─────────────────────────────────────────────────────────────────────────────
export function deactivateAvatarMode() {
  S.isAvatarMode = false;
  _stopBlinkLoop();
  _stopIdleAnimLoop();   // cancel idle animation on deactivation
  clearTimeout(_mouthRelaxTimer);
  if (dom.avatarContainer) dom.avatarContainer.style.display = 'none';
  if (synth.speaking) synth.cancel();
  isBlinking    = false;
  currentViseme = 'happy';
  updateAvatarImage();
  if (dom.avatarSubtitles) dom.avatarSubtitles.textContent = 'Ask me anything about TARUMT!';
  setAvatarStatus('ready');
  if (dom.avatarModeIcon) { dom.avatarModeIcon.style.color = ''; dom.avatarModeIcon.style.filter = ''; }
}

// ─────────────────────────────────────────────────────────────────────────────
// § 10 — Avatar mode toggle UI wiring
// Called explicitly from main.js after DOM is ready.
// ─────────────────────────────────────────────────────────────────────────────
export function initAvatarToggle() {
  const avatarModeIcon = dom.avatarModeIcon;
  if (avatarModeIcon) {
    avatarModeIcon.addEventListener('click', () => {
      S.isAvatarMode = !S.isAvatarMode;
      if (S.isAvatarMode) {
        dom.avatarContainer.style.display = 'flex';
        dom.avatarContainer.classList.toggle('landing', S.mode === 'landing');
        avatarModeIcon.style.color  = '#3b82f6';
        avatarModeIcon.style.filter = 'drop-shadow(0 0 6px #3b82f6)';
        setAvatarStatus('ready');   // enters idle → starts blink loop
      } else {
        deactivateAvatarMode();
      }
    });
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// Utilities
// ─────────────────────────────────────────────────────────────────────────────
function _sleep(ms) { return new Promise(r => setTimeout(r, ms)); }