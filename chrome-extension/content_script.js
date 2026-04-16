/**
 * content_script.js
 *
 * Injected into ALL frames (main document + all iframes) on every page.
 * Stays completely dormant until it receives an ENABLE_MAPPING message from
 * the background service worker.
 *
 * When active:
 *   - Hovering over a fillable element highlights it and shows a tooltip.
 *   - Clicking a fillable element opens an inline save modal (shadow DOM).
 *   - On save, sends FIELD_SAVED to the background to persist the mapping.
 *
 * All overlay UI (tooltip, modal) lives inside a shadow DOM host so the
 * extension styles never bleed into the host page and the host page styles
 * never bleed into the extension UI.
 */

(function () {
  'use strict';

  // ── Fillable element selector (mirrors inspector.py) ─────────────────────
  const FILLABLE_SELECTOR =
    "input:not([type='hidden']):not([type='submit'])" +
    ":not([type='button']):not([type='reset']):not([type='image'])," +
    'select,' +
    'textarea,' +
    "[role='combobox']," +
    "[role='listbox']";

  // ── Clickable element selector (buttons, links, ARIA interactive) ─────────
  const CLICKABLE_SELECTOR =
    'button,' +
    "input[type='submit']," +
    "input[type='button']," +
    "input[type='reset']," +
    "input[type='image']," +
    'a[href],' +
    "[role='button']," +
    "[role='link']," +
    "[role='menuitem']," +
    "[role='menuitemcheckbox']," +
    "[role='menuitemradio']," +
    "[role='tab']";

  // ── Module-level state ────────────────────────────────────────────────────
  let mappingActive      = false;
  let currentTarget      = null;   // element currently highlighted
  let currentIsClickable = false;  // true when currentTarget is a click action, not a fill field
  let savedOutline       = '';
  let savedOutlineOffset = '';

  // Shadow DOM refs
  let shadowHost = null;
  let shadowRoot = null;
  let tooltipEl  = null;

  // ── Shadow DOM ────────────────────────────────────────────────────────────

  function ensureShadowRoot() {
    if (shadowHost) return;

    shadowHost = document.createElement('field-mapper-root');
    // Reset all inherited styles; position fixed at top-left of viewport.
    shadowHost.style.cssText =
      'all:initial;position:fixed;top:0;left:0;z-index:2147483647;pointer-events:none;';
    document.body.appendChild(shadowHost);

    shadowRoot = shadowHost.attachShadow({ mode: 'open' });

    const style = document.createElement('style');
    style.textContent = `
      /* ── Tooltip ── */
      #fm-tooltip {
        position: fixed;
        background: #1e293b;
        color: #f1f5f9;
        border: 1px solid #2563eb;
        border-radius: 6px;
        padding: 8px 12px;
        font: 12px/1.6 monospace;
        max-width: 360px;
        pointer-events: none;
        z-index: 2147483647;
        box-shadow: 0 4px 14px rgba(0,0,0,0.5);
        display: none;
      }
      .fm-row { display: flex; gap: 8px; }
      .fm-key { color: #94a3b8; min-width: 64px; flex-shrink: 0; }
      .fm-val { color: #e2e8f0; word-break: break-all; white-space: normal; }

      /* ── Modal backdrop ── */
      #fm-modal-backdrop {
        position: fixed;
        inset: 0;
        background: rgba(0,0,0,0.45);
        z-index: 2147483646;
        display: none;
        justify-content: center;
        align-items: center;
        pointer-events: all;
      }
      #fm-modal-backdrop.visible { display: flex; }

      /* ── Modal box ── */
      #fm-modal {
        background: #1e293b;
        border: 1px solid #2563eb;
        border-radius: 8px;
        padding: 20px 20px 16px;
        min-width: 300px;
        max-width: 460px;
        width: 90vw;
        color: #f1f5f9;
        font: 13px/1.6 system-ui, sans-serif;
        box-shadow: 0 8px 28px rgba(0,0,0,0.65);
      }
      #fm-modal h3 {
        margin: 0 0 12px;
        font-size: 14px;
        color: #93c5fd;
      }
      #fm-modal .fm-meta {
        background: #0f172a;
        border-radius: 4px;
        padding: 10px 12px;
        font: 11px/1.8 monospace;
        margin-bottom: 14px;
      }
      #fm-modal label {
        display: block;
        font-size: 12px;
        color: #94a3b8;
        margin-bottom: 4px;
      }
      #fm-modal input[type="text"] {
        width: 100%;
        box-sizing: border-box;
        background: #0f172a;
        border: 1px solid #334155;
        border-radius: 4px;
        color: #f1f5f9;
        font: 13px monospace;
        padding: 7px 10px;
        outline: none;
        margin-bottom: 16px;
      }
      #fm-modal input[type="text"]:focus { border-color: #2563eb; }
      #fm-modal .fm-btns {
        display: flex;
        gap: 8px;
        justify-content: flex-end;
      }
      #fm-modal button {
        padding: 6px 18px;
        border-radius: 4px;
        border: none;
        font: 13px system-ui, sans-serif;
        cursor: pointer;
      }
      #fm-save-btn   { background: #2563eb; color: #fff; }
      #fm-save-btn:hover { background: #1d4ed8; }
      #fm-cancel-btn { background: #334155; color: #cbd5e1; }
      #fm-cancel-btn:hover { background: #475569; }
    `;
    shadowRoot.appendChild(style);

    // Tooltip
    tooltipEl = document.createElement('div');
    tooltipEl.id = 'fm-tooltip';
    shadowRoot.appendChild(tooltipEl);

    // Modal backdrop + modal box
    const backdrop = document.createElement('div');
    backdrop.id = 'fm-modal-backdrop';
    const modalBox = document.createElement('div');
    modalBox.id = 'fm-modal';
    backdrop.appendChild(modalBox);
    shadowRoot.appendChild(backdrop);

    // Close modal on backdrop click
    backdrop.addEventListener('click', (e) => {
      if (e.target === backdrop) hideModal();
    });
  }

  // ── Utilities ─────────────────────────────────────────────────────────────

  /** Frame identifier: "main" for top-level document, full href for iframes. */
  function getFrameId() {
    return window === window.top ? 'main' : window.location.href;
  }

  /**
   * Compare a stored frame URL from config.json against this frame's URL.
   * Only the base path (before any ';' matrix params or '?' query string) is
   * compared — all Angular matrix params are ignored because they include
   * session- and inspection-specific values (serviceEventLocationId, assetId,
   * assetNbr, inputAssetNumber, etc.) that change every browser session.
   */
  function frameUrlMatches(storedUrl) {
    if (storedUrl === 'main') return window === window.top;
    if (window === window.top) return false;
    function baseOf(url) {
      return decodeURIComponent(url).split('?')[0].split(';')[0];
    }
    return baseOf(storedUrl) === baseOf(window.location.href);
  }

  /** True if el is a fillable form element. */
  function isFillable(el) {
    return el && el.nodeType === Node.ELEMENT_NODE && el.matches(FILLABLE_SELECTOR);
  }

  function escHtml(s) {
    return String(s || '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  // ── Label resolution (9-tier fallback, ported from inspector.py) ──────────

  function resolveLabel(el) {
    const trim = (s) => s.trim().replace(/[:\s*]+$/, '');

    // 1. <label for="id">
    if (el.id) {
      const lbl = document.querySelector('label[for="' + el.id + '"]');
      if (lbl) return trim(lbl.innerText);
    }
    // 2. aria-label
    const ariaLabel = el.getAttribute('aria-label');
    if (ariaLabel) return trim(ariaLabel);

    // 3. aria-labelledby
    const lblId = el.getAttribute('aria-labelledby');
    if (lblId) {
      const lbl = document.getElementById(lblId);
      if (lbl) return trim(lbl.innerText);
    }
    // 4. Ancestor <label>
    const parentLabel = el.closest('label');
    if (parentLabel) {
      return trim(parentLabel.innerText.replace(el.value || '', ''));
    }
    // 5. title attribute
    const title = el.getAttribute('title');
    if (title) return trim(title);

    // 6. Previous <td> in same <tr> (ASP.NET table-based forms)
    const td = el.closest('td');
    if (td) {
      const prevTd = td.previousElementSibling;
      if (prevTd) return trim(prevTd.innerText);
    }
    // 7. Previous sibling element text
    const prev = el.previousElementSibling;
    if (prev && prev.innerText) {
      const t = prev.innerText.trim();
      if (t.length > 0 && t.length < 80) return trim(t);
    }
    // 8. Parent element text (minus child inputs)
    const parent = el.parentElement;
    if (parent) {
      const clone = parent.cloneNode(true);
      clone.querySelectorAll('input,select,textarea,button').forEach((c) => c.remove());
      const t = clone.innerText.trim();
      if (t.length > 0 && t.length < 60) return trim(t);
    }
    // 9. placeholder as last resort
    return (el.placeholder || '').trim();
  }

  // ── Selector generation (priority: #id > [name=] > full CSS path) ─────────

  function buildSelector(el) {
    if (el.id) return '#' + el.id;
    if (el.name) return '[name="' + el.name + '"]';
    // Build a full ancestor path so :nth-of-type at each level is scoped to
    // its parent's children — matching what document.querySelector() expects.
    const parts = [];
    let node = el;
    while (node && node.nodeType === Node.ELEMENT_NODE && node.tagName !== 'BODY') {
      const parent = node.parentElement;
      if (!parent) break;
      const sameTag = Array.from(parent.children).filter((c) => c.tagName === node.tagName);
      const nth = sameTag.indexOf(node) + 1;
      const seg = node.tagName.toLowerCase() + (sameTag.length > 1 ? ':nth-of-type(' + nth + ')' : '');
      parts.unshift(seg);
      if (node.id) { parts[0] = '#' + node.id; break; }
      node = parent;
    }
    return parts.join(' > ');
  }

  // ── Field metadata ────────────────────────────────────────────────────────

  function getFieldInfo(el) {
    // Capture current option texts for select/listbox elements.
    let options_observed = [];
    if (el.tagName === 'SELECT') {
      options_observed = Array.from(el.options).map((o) => o.text.trim()).filter(Boolean);
    } else if (el.getAttribute('role') === 'listbox') {
      options_observed = Array.from(
        el.querySelectorAll('[role="option"]')
      ).map((o) => o.textContent.trim()).filter(Boolean);
    }

    // Detect PrimeNG p-calendar: the native input is type="text" but lives
    // inside a <p-calendar> custom element. Override to "date" so that
    // fill_form.py uses the correct calendar-filling strategy automatically.
    const rawType = el.type || el.getAttribute('type') || el.getAttribute('role') || el.tagName.toLowerCase();
    const detectedType = el.closest('p-calendar') ? 'date' : rawType;

    return {
      tag:              el.tagName.toLowerCase(),
      id:               el.id || '',
      name:             el.name || '',
      type:             detectedType,
      label:            resolveLabel(el),
      selector:         buildSelector(el),
      frame:            getFrameId(),
      options_observed: options_observed,
    };
  }

  // ── Tooltip ───────────────────────────────────────────────────────────────

  function row(key, val) {
    return (
      '<div class="fm-row">' +
      '<span class="fm-key">' + key + '</span>' +
      '<span class="fm-val">' + escHtml(val || '\u2014') + '</span>' +
      '</div>'
    );
  }

  function showTooltip(info, clientX, clientY) {
    ensureShadowRoot();
    tooltipEl.innerHTML =
      row('tag', info.tag) +
      row('type', info.type) +
      row('id', info.id) +
      row('name', info.name) +
      row('label', info.label) +
      row('frame', info.frame) +
      row('selector', info.selector);

    tooltipEl.style.display = 'block';

    // Position near cursor, keeping inside the viewport
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    const tw = tooltipEl.offsetWidth  || 280;
    const th = tooltipEl.offsetHeight || 120;
    let left = clientX + 16;
    let top  = clientY + 16;
    if (left + tw > vw - 8) left = clientX - tw - 16;
    if (top  + th > vh - 8) top  = clientY - th - 16;
    tooltipEl.style.left = left + 'px';
    tooltipEl.style.top  = top  + 'px';
  }

  function hideTooltip() {
    if (tooltipEl) tooltipEl.style.display = 'none';
  }

  // ── Modal ─────────────────────────────────────────────────────────────────

  function showModal(info) {
    ensureShadowRoot();
    const backdrop = shadowRoot.getElementById('fm-modal-backdrop');
    const modalBox  = shadowRoot.getElementById('fm-modal');

    // Build suggested key from label/name/id
    const suggested = (info.label || info.name || info.id || '')
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '_')
      .replace(/^_+|_+$/g, '');

    const optionsRow = info.options_observed && info.options_observed.length
      ? row('options', info.options_observed.slice(0, 5).join(', ') +
          (info.options_observed.length > 5 ? '…' : ''))
      : '';

    const actionRow = info.isClickAction ? row('action', 'click') : '';
    const requiredRow = info.isClickAction
      ? ''
      : '<div class="fm-required-row">' +
          '<input id="fm-required-chk" type="checkbox" />' +
          '<label for="fm-required-chk" style="display:inline;margin-left:6px;font-size:12px;color:#94a3b8;">Required field</label>' +
        '</div>';

    modalBox.innerHTML =
      '<h3>' + (info.isClickAction ? 'Label this click action' : 'Label this field') + '</h3>' +
      '<div class="fm-meta">' +
        row('tag',      info.tag) +
        row('type',     info.type) +
        row('id',       info.id) +
        row('name',     info.name) +
        row('label',    info.label) +
        row('frame',    info.frame) +
        row('selector', info.selector) +
        optionsRow +
        actionRow +
      '</div>' +
      '<label for="fm-key-input">Key name (e.g. ' + (info.isClickAction ? 'submit_btn, next_step' : 'pickup_date, carrier_name') + ')</label>' +
      '<input id="fm-key-input" type="text" placeholder="my_key" autocomplete="off" />' +
      requiredRow +
      '<div class="fm-btns">' +
        '<button id="fm-cancel-btn">Cancel</button>' +
        '<button id="fm-save-btn">Save</button>' +
      '</div>';

    const keyInput = shadowRoot.getElementById('fm-key-input');
    keyInput.value = suggested;

    backdrop.classList.add('visible');
    shadowHost.style.pointerEvents = 'all';

    keyInput.focus();
    keyInput.select();

    shadowRoot.getElementById('fm-save-btn').onclick   = () => saveField(info);
    shadowRoot.getElementById('fm-cancel-btn').onclick = hideModal;
    keyInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter')  saveField(info);
      if (e.key === 'Escape') hideModal();
    });
  }

  function hideModal() {
    if (!shadowRoot) return;
    const backdrop = shadowRoot.getElementById('fm-modal-backdrop');
    if (backdrop) backdrop.classList.remove('visible');
    if (shadowHost) shadowHost.style.pointerEvents = 'none';
  }

  function saveField(info) {
    const keyInput  = shadowRoot && shadowRoot.getElementById('fm-key-input');
    const reqChk    = shadowRoot && shadowRoot.getElementById('fm-required-chk');
    const key      = (keyInput ? keyInput.value.trim() : '') || info.selector;
    const required = (!info.isClickAction && reqChk) ? reqChk.checked : false;
    hideModal();
    chrome.runtime.sendMessage({
      type:             'FIELD_SAVED',
      key:              key,
      selector:         info.selector,
      frame:            info.frame,
      tag:              info.tag,
      fieldType:        info.isClickAction ? 'click' : info.type,
      id:               info.id,
      name:             info.name,
      label:            info.label,
      options_observed: info.options_observed || [],
      required:         required,
    });
  }

  // ── Element highlight ─────────────────────────────────────────────────────

  function applyHighlight(el, isClickable) {
    savedOutline       = el.style.outline;
    savedOutlineOffset = el.style.outlineOffset;
    el.style.outline       = isClickable ? '2px dashed #f59e0b' : '2px dashed #2563eb';
    el.style.outlineOffset = '2px';
  }

  function removeHighlight(el) {
    if (!el) return;
    el.style.outline       = savedOutline;
    el.style.outlineOffset = savedOutlineOffset;
  }

  // ── DOM event handlers ────────────────────────────────────────────────────

  function onMouseOver(e) {
    // Use closest() so hovering a child of a fillable widget (e.g. an option
    // inside a [role="listbox"]) still highlights the containing fillable element.
    let el = e.target.closest ? e.target.closest(FILLABLE_SELECTOR) : null;
    let isClickable = false;
    if (!el) {
      el = e.target.closest ? e.target.closest(CLICKABLE_SELECTOR) : null;
      isClickable = !!el;
    }
    if (!el) return;
    if (currentTarget && currentTarget !== el) {
      removeHighlight(currentTarget);
    }
    currentTarget = el;
    currentIsClickable = isClickable;
    applyHighlight(el, isClickable);
    showTooltip(getFieldInfo(el), e.clientX, e.clientY);
  }

  function onMouseMove(e) {
    if (!currentTarget) return;
    if (isFillable(e.target)) {
      showTooltip(getFieldInfo(currentTarget), e.clientX, e.clientY);
    }
  }

  function onMouseOut(e) {
    if (!currentTarget) return;
    // Don't dismiss when the cursor moves from the widget into a child element
    // (e.g. from a listbox container into one of its option children).
    if (currentTarget.contains(e.relatedTarget)) return;
    if (e.target === currentTarget || currentTarget.contains(e.target)) {
      removeHighlight(currentTarget);
      currentTarget = null;
      currentIsClickable = false;
      hideTooltip();
    }
  }

  function onClick(e) {
    // Use closest() so clicking inside a listbox/combobox child opens the modal
    // for the containing fillable widget instead of being swallowed.
    let el = e.target.closest ? e.target.closest(FILLABLE_SELECTOR) : null;
    let isClickAction = false;
    if (!el) {
      el = e.target.closest ? e.target.closest(CLICKABLE_SELECTOR) : null;
      isClickAction = !!el;
    }
    if (!el) return;
    e.stopPropagation();
    e.preventDefault();
    hideTooltip();
    const info = getFieldInfo(el);
    info.isClickAction = isClickAction;
    showModal(info);
  }

  // ── Activation / Deactivation ─────────────────────────────────────────────

  function enable() {
    if (mappingActive) return;
    mappingActive = true;
    document.addEventListener('mouseover', onMouseOver, true);
    document.addEventListener('mousemove', onMouseMove, true);
    document.addEventListener('mouseout',  onMouseOut,  true);
    document.addEventListener('click',     onClick,     true);
  }

  function disable() {
    if (!mappingActive) return;
    mappingActive = false;
    document.removeEventListener('mouseover', onMouseOver, true);
    document.removeEventListener('mousemove', onMouseMove, true);
    document.removeEventListener('mouseout',  onMouseOut,  true);
    document.removeEventListener('click',     onClick,     true);
    if (currentTarget) {
      removeHighlight(currentTarget);
      currentTarget = null;
      currentIsClickable = false;
    }
    hideTooltip();
    hideModal();
  }

  // ── Message listener ──────────────────────────────────────────────────────

  chrome.runtime.onMessage.addListener((msg) => {
    if (msg.type === 'ENABLE_MAPPING')  enable();
    if (msg.type === 'DISABLE_MAPPING') disable();

    if (msg.type === 'HIGHLIGHT_FIELD') {
      // Only act if this frame matches the stored frame URL.
      if (!frameUrlMatches(msg.frame)) return;

      // Resolve the element — handles both CSS selectors and the legacy
      // global-nth pattern (e.g. 'input:nth-of-type(14)').
      const NTH_GLOBAL = /^(\w+):nth-of-type\((\d+)\)$/;
      const m = NTH_GLOBAL.exec(msg.selector);
      const el = m
        ? document.querySelectorAll(m[1])[parseInt(m[2], 10) - 1]
        : document.querySelector(msg.selector);

      if (!el) return;

      // Scroll element into view and flash a green outline for 3 seconds.
      el.scrollIntoView({ behavior: 'smooth', block: 'center' });
      const prevOutline       = el.style.outline;
      const prevOutlineOffset = el.style.outlineOffset;
      el.style.outline       = '3px solid #00ff88';
      el.style.outlineOffset = '2px';
      setTimeout(() => {
        el.style.outline       = prevOutline;
        el.style.outlineOffset = prevOutlineOffset;
      }, 3000);
    }

    if (msg.type === 'CLICK_FIELD') {
      // Only act if this frame matches the stored frame URL.
      if (!frameUrlMatches(msg.frame)) return;

      const NTH_GLOBAL = /^(\w+):nth-of-type\((\d+)\)$/;
      const m = NTH_GLOBAL.exec(msg.selector);
      const el = m
        ? document.querySelectorAll(m[1])[parseInt(m[2], 10) - 1]
        : document.querySelector(msg.selector);

      if (!el) return;

      // Scroll into view, flash orange briefly, then fire the click.
      el.scrollIntoView({ behavior: 'smooth', block: 'center' });
      const prevOutline       = el.style.outline;
      const prevOutlineOffset = el.style.outlineOffset;
      el.style.outline       = '3px solid #f59e0b';
      el.style.outlineOffset = '2px';
      setTimeout(() => {
        el.style.outline       = prevOutline;
        el.style.outlineOffset = prevOutlineOffset;
        el.click();
      }, 400);
    }
  });
})();
