/**
 * modules/test_images.js
 * ----------------------
 * Loads available sample exam result slips from GET /api/v1/test-images
 * and renders them as a clickable grid in the landing view.
 *
 * Clicking a card:
 *   - Fetches the image as a Blob (File-like)
 *   - Sets it in the Attach state / chip
 *   - Calls ScanResults.scanAndEvaluate() directly
 */

import { API, S } from './state.js';
import { ScanResults, Attach } from './chat.js';


/**
 * Badge class and label per qualification type.
 */
const BADGE_MAP = {
  'SPM':     { cls: 'badge-spm',    label: 'SPM' },
  'O-Level': { cls: 'badge-olevel', label: 'O-Level' },
  'A-Level': { cls: 'badge-alevel', label: 'A-Level' },
};

export const TestImages = {

  /** Fetch the image list from the server and render the grid. */
  async init() {
    const grid = document.getElementById('test-images-grid');
    if (!grid) return;

    // Wire the lightbox close button
    const modal     = document.getElementById('test-img-modal');
    const modalClose = document.getElementById('test-img-modal-close');
    if (modal && modalClose) {
      modalClose.addEventListener('click', () => modal.classList.remove('open'));
      modal.addEventListener('click', e => { if (e.target === modal) modal.classList.remove('open'); });
      document.addEventListener('keydown', e => { if (e.key === 'Escape') modal.classList.remove('open'); });
    }

    try {
      const res  = await fetch(API.TEST_IMAGES);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const list = await res.json();

      if (!list || list.length === 0) {
        grid.innerHTML = '<p style="text-align:center;color:var(--text-secondary);font-size:12px;">No sample images available.</p>';
        return;
      }

      grid.innerHTML = '';
      list.forEach(item => TestImages._renderCard(grid, item));
    } catch (e) {
      console.warn('[TestImages] Failed to load sample images:', e);
      // Silently hide on network error — landing page still works fine
      const container = document.querySelector('.test-images-container');
      if (container) container.style.display = 'none';
    }
  },


  /**
   * Build one card and append it to the grid.
   * @param {HTMLElement} grid
   * @param {{ filename, title, type, description, url }} item
   */
  _renderCard(grid, item) {
    const badge = BADGE_MAP[item.type] || { cls: 'badge-spm', label: item.type };

    const card = document.createElement('button');
    card.className  = 'test-img-card';
    card.type       = 'button';
    card.title      = `${item.description}\n\nClick to scan • Right-click to preview`;
    card.dataset.url      = item.url;
    card.dataset.filename = item.filename;
    card.dataset.type     = item.type;

    card.innerHTML = `
      <img
        class="test-img-thumb"
        src="${item.url}"
        alt="${item.title} preview"
        loading="lazy"
        draggable="false"
      />
      <div class="test-img-footer">
        <span class="test-img-type-badge ${badge.cls}">${badge.label}</span>
        <span class="test-img-title">${item.title}</span>
      </div>
    `;

    // Left-click → scan pipeline
    card.addEventListener('click', () => TestImages._onCardClick(item));

    // Right-click → open full-size lightbox for visual inspection
    card.addEventListener('contextmenu', e => {
      e.preventDefault();
      const modal    = document.getElementById('test-img-modal');
      const modalImg = document.getElementById('test-img-modal-img');
      if (modal && modalImg) {
        modalImg.src = item.url;
        modalImg.alt = item.title;
        modal.classList.add('open');
      }
    });

    grid.appendChild(card);
  },

  /**
   * Handle clicking a card — fetch the image, turn it into a File,
   * then trigger the scan pipeline.
   * @param {{ url, filename, title, type }} item
   */
  async _onCardClick(item) {
    // Visual feedback
    const allCards = document.querySelectorAll('.test-img-card');
    allCards.forEach(c => c.style.opacity = '0.5');

    try {
      // Fetch the image as a blob
      const res  = await fetch(item.url);
      if (!res.ok) throw new Error(`Could not fetch image: HTTP ${res.status}`);
      const blob = await res.blob();

      // Wrap in a File so we reuse the existing Attach / ScanResults pipeline
      const file = new File([blob], item.filename, { type: blob.type || 'image/png' });

      // Show the file chip in the input area
      Attach.clear();
      S.attachedFile = file;
      Attach.showChip(file);


      // Immediately trigger the scan (user doesn't need to press Send)
      await ScanResults.scanAndEvaluate(file, true);

    } catch (e) {
      console.error('[TestImages] Card click error:', e);
      // Restore opacity and show toast if available
      if (window.showToast) showToast(`⚠️ Failed to load image: ${e.message}`, 4000);
    } finally {
      allCards.forEach(c => c.style.opacity = '');
    }
  },

  /** Hide the test-images section (called when user enters chat mode). */
  hide() {
    const container = document.querySelector('.test-images-container');
    if (container) container.style.display = 'none';
  },

  /** Show the test-images section (called when user goes back to landing). */
  show() {
    const container = document.querySelector('.test-images-container');
    if (container) container.style.display = '';
  },
};
