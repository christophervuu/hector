/**
 * background.js — Service worker for the Field Mapper extension.
 *
 * Responsibilities:
 *   TOGGLE_MAPPING       — flip mappingActive in storage, broadcast ENABLE/DISABLE
 *                          to all content scripts in the active tab (all frames).
 *   FIELD_SAVED          — upsert a field entry into chrome.storage.local,
 *                          storing full metadata and maintaining field_order.
 *   CLEAR_FIELDS         — wipe all saved fields, field_order, workflow_meta,
 *                          and repeat_groups.
 *   GET_FIELDS           — return current saved fields (convenience for popup).
 *   HIGHLIGHT_FIELD      — forward a highlight request to all frames in the active tab.
 *   SAVE_REPEAT_GROUP    — upsert a repeat group definition.
 *   DELETE_REPEAT_GROUP  — remove a repeat group by key.
 *   GET_REPEAT_GROUPS    — return all saved repeat group definitions.
 */

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg.type === 'TOGGLE_MAPPING') {
    toggleMapping().then(sendResponse).catch(() => sendResponse({ mappingActive: false }));
    return true;
  }

  if (msg.type === 'FIELD_SAVED') {
    saveField(msg).then(() => sendResponse({ ok: true })).catch(() => sendResponse({ ok: false }));
    return true;
  }

  if (msg.type === 'GET_FIELDS') {
    chrome.storage.local.get(['fields'], (result) => {
      sendResponse({ fields: result.fields || {} });
    });
    return true;
  }

  if (msg.type === 'CLEAR_FIELDS') {
    chrome.storage.local.set(
      { fields: {}, field_order: [], workflow_meta: {}, repeat_groups: {} },
      () => sendResponse({ ok: true })
    );
    return true;
  }

  if (msg.type === 'HIGHLIGHT_FIELD') {
    forwardToActiveTab(msg).then(() => sendResponse({ ok: true })).catch(() => sendResponse({ ok: false }));
    return true;
  }

  if (msg.type === 'SAVE_REPEAT_GROUP') {
    chrome.storage.local.get(['repeat_groups'], (result) => {
      const groups = result.repeat_groups || {};
      groups[msg.key] = { fields: msg.fields };
      chrome.storage.local.set({ repeat_groups: groups }, () => sendResponse({ ok: true }));
    });
    return true;
  }

  if (msg.type === 'DELETE_REPEAT_GROUP') {
    chrome.storage.local.get(['repeat_groups'], (result) => {
      const groups = result.repeat_groups || {};
      delete groups[msg.key];
      chrome.storage.local.set({ repeat_groups: groups }, () => sendResponse({ ok: true }));
    });
    return true;
  }

  if (msg.type === 'GET_REPEAT_GROUPS') {
    chrome.storage.local.get(['repeat_groups'], (result) => {
      sendResponse({ repeat_groups: result.repeat_groups || {} });
    });
    return true;
  }
});

/**
 * Flip mappingActive in storage and broadcast the new state to all frames
 * in the currently active tab.
 */
async function toggleMapping() {
  const data = await chrome.storage.local.get(['mappingActive']);
  const next = !data.mappingActive;
  await chrome.storage.local.set({ mappingActive: next });

  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (tab) {
    const msgType = next ? 'ENABLE_MAPPING' : 'DISABLE_MAPPING';
    chrome.tabs.sendMessage(tab.id, { type: msgType }).catch(() => {});
  }

  return { mappingActive: next };
}

/**
 * Upsert a single field entry into chrome.storage.local.
 * Stores full metadata and maintains field_order (preserving click order).
 * Re-saving an existing key updates its data but keeps its original position.
 */
async function saveField(msg) {
  const data        = await chrome.storage.local.get(['fields', 'field_order']);
  const fields      = data.fields      || {};
  const field_order = data.field_order || [];

  fields[msg.key] = {
    selector:         msg.selector,
    frame:            msg.frame,
    type:             msg.fieldType        || '',
    label:            msg.label            || '',
    tag:              msg.tag              || '',
    options_observed: msg.options_observed || [],
    required:         msg.required         || false,
  };

  // Append to field_order only on first save of this key (preserves click order).
  if (!field_order.includes(msg.key)) {
    field_order.push(msg.key);
  }

  await chrome.storage.local.set({ fields, field_order });
}

/**
 * Forward a message to all frames of the currently active tab.
 * Used for HIGHLIGHT_FIELD so content_script.js in every frame receives it
 * and can decide whether the frame URL matches.
 */
async function forwardToActiveTab(msg) {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (tab) {
    chrome.tabs.sendMessage(tab.id, msg).catch(() => {});
  }
}
