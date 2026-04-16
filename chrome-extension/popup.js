/**
 * popup.js — Extension popup UI logic.
 *
 * Responsibilities:
 *   - Render the list of saved field mappings (Mapped Fields tab).
 *   - Toggle mapping mode (via background service worker).
 *   - Export saved mappings as config.json.
 *   - Clear all saved mappings.
 *   - Live-update when fields are saved from content scripts.
 *   - Data Preview tab: render field cards with pending_data values,
 *     highlight individual fields, load new data, trigger Fill All.
 */

const toggleBtn    = document.getElementById('toggle-btn');
const fieldList    = document.getElementById('field-list');
const emptyState   = document.getElementById('empty-state');
const exportBtn    = document.getElementById('export-btn');
const clearBtn     = document.getElementById('clear-btn');
const groupBtn     = document.getElementById('group-btn');
const fillAllBtn   = document.getElementById('fill-all-btn');
const workflowNameInput = document.getElementById('workflow-name-input');
const workflowDescInput = document.getElementById('workflow-desc-input');

// Group panel elements
const groupPanel      = document.getElementById('group-panel');
const groupNameInput  = document.getElementById('group-name-input');
const groupConfirmBtn = document.getElementById('group-confirm-btn');
const groupCancelBtn  = document.getElementById('group-cancel-btn');

// Preview tab elements
const previewList      = document.getElementById('preview-list');
const previewEmpty     = document.getElementById('preview-empty-state');
const loadDataBtn      = document.getElementById('load-data-btn');
const loadDataForm     = document.getElementById('load-data-form');
const loadDataInput    = document.getElementById('load-data-input');
const loadDataSave     = document.getElementById('load-data-save');
const loadDataCancel   = document.getElementById('load-data-cancel');

// Tab elements
const tabBtns          = document.querySelectorAll('.tab-btn');
const mappingWrapper   = document.getElementById('mapping-wrapper');
const previewWrapper   = document.getElementById('preview-wrapper');

// ── Helpers ───────────────────────────────────────────────────────────────

function escHtml(s) {
  return String(s)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function truncate(s, n) {
  return s.length > n ? s.slice(0, n - 1) + '…' : s;
}

// ── Tabs ──────────────────────────────────────────────────────────────────

tabBtns.forEach((btn) => {
  btn.addEventListener('click', () => {
    tabBtns.forEach((b) => b.classList.remove('active'));
    btn.classList.add('active');
    const tab = btn.dataset.tab;
    if (tab === 'mapping') {
      mappingWrapper.classList.remove('hidden');
      previewWrapper.classList.add('hidden');
      exportBtn.classList.remove('hidden');
      clearBtn.classList.remove('hidden');
      fillAllBtn.classList.add('hidden');
    } else {
      mappingWrapper.classList.add('hidden');
      previewWrapper.classList.remove('hidden');
      exportBtn.classList.add('hidden');
      clearBtn.classList.add('hidden');
      fillAllBtn.classList.remove('hidden');
    }
  });
});

// ── Group mode state ──────────────────────────────────────────────────────
let groupMode = false;
let _currentFields = {};
let _currentGroups = {};

function updateGroupBtn(fields) {
  if (!groupBtn) return;
  Object.keys(fields).length >= 2
    ? groupBtn.classList.remove('hidden')
    : groupBtn.classList.add('hidden');
}

// ── Render: Mapped Fields ─────────────────────────────────────────────────

function renderFields(fields, repeatGroups) {
  repeatGroups = repeatGroups || {};
  _currentFields  = fields;
  _currentGroups  = repeatGroups;
  const entries      = Object.entries(fields);
  const groupEntries = Object.entries(repeatGroups);

  if (entries.length === 0 && groupEntries.length === 0) {
    emptyState.style.display = 'block';
    fieldList.innerHTML = '';
    updateGroupBtn(fields);
    return;
  }
  emptyState.style.display = 'none';
  updateGroupBtn(fields);

  const groupHtml = groupEntries.map(([gKey, gVal]) => {
    const badges = (gVal.fields || []).map(
      (f) => `<span class="group-member-badge">${escHtml(f)}</span>`
    ).join(' ');
    return `
      <li class="repeat-group-entry">
        <div class="field-key">${escHtml(gKey)} <span class="field-badge repeat">\u21ba repeat</span></div>
        <div class="field-meta">fields: ${badges}</div>
        <button class="btn-delete-group" data-key="${escHtml(gKey)}">&#10005; Remove</button>
      </li>`;
  }).join('');

  const fieldHtml = entries.map(([key, val]) => {
    const isClick = val.type === 'click';
    const typeBadge = isClick
      ? '<span class="field-badge click">\uD83D\uDDB1\uFE0F click</span>'
      : (val.type ? `<span class="field-badge type">${escHtml(val.type)}</span>` : '');
    const requiredBadge = (!isClick && val.required)
      ? '<span class="field-badge required">required</span>'
      : '';
    const optionsNote = (!isClick && val.options_observed && val.options_observed.length)
      ? `<div class="field-options">options: ${escHtml(val.options_observed.slice(0, 4).join(', '))}${val.options_observed.length > 4 ? '\u2026' : ''}</div>`
      : '';
    const checkbox = groupMode
      ? `<input type="checkbox" class="field-select-chk" data-key="${escHtml(key)}" style="margin-right:6px;" />`
      : '';
    return `
      <li>
        <div class="field-key">${checkbox}${escHtml(key)} ${typeBadge}${requiredBadge}</div>
        <div class="field-meta">
          ${val.label ? `<div>${escHtml(val.label)}</div>` : ''}
          selector: ${escHtml(val.selector)}<br>
          frame: ${escHtml(val.frame)}
        </div>
        ${optionsNote}
      </li>`;
  }).join('');

  fieldList.innerHTML = groupHtml + fieldHtml;

  fieldList.querySelectorAll('.btn-delete-group').forEach((btn) => {
    btn.addEventListener('click', () => {
      const key = btn.dataset.key;
      chrome.runtime.sendMessage({ type: 'DELETE_REPEAT_GROUP', key }, () => {
        const updated = Object.assign({}, _currentGroups);
        delete updated[key];
        renderFields(_currentFields, updated);
      });
    });
  });
}

function renderToggleBtn(active) {
  if (active) {
    toggleBtn.textContent = '\u23F9 Stop Mapping';
    toggleBtn.classList.add('active');
  } else {
    toggleBtn.textContent = '\u25B6 Start Mapping';
    toggleBtn.classList.remove('active');
  }
}

// ── Render: Data Preview ──────────────────────────────────────────────────

function renderPreview(fields, pendingData) {
  const entries = Object.entries(fields);
  if (entries.length === 0) {
    previewEmpty.style.display = 'block';
    previewList.innerHTML = '';
    return;
  }
  previewEmpty.style.display = 'none';

  previewList.innerHTML = entries
    .map(([key, cfg]) => {
      const isClick = cfg.type === 'click';
      let valueHtml;
      if (isClick) {
        valueHtml = `<button class="btn-click-action" data-key="${escHtml(key)}">&#9654; Click</button>`;
      } else {
        const raw = pendingData ? pendingData[key] : undefined;
        if (raw === undefined || raw === null) {
          valueHtml = `<div class="preview-card-value missing">— no value in data —</div>`;
        } else if (Array.isArray(raw)) {
          const items = raw.map((v) => `<li>${escHtml(String(v))}</li>`).join('');
          valueHtml = `<ol class="preview-value-list">${items}</ol>`;
        } else {
          valueHtml = `<div class="preview-card-value">${escHtml(String(raw))}</div>`;
        }
      }

      const actionBtn = isClick
        ? ''
        : `<button class="btn-highlight" data-key="${escHtml(key)}">&#9679; Highlight Field</button>`;

      return `
        <li class="preview-card" data-key="${escHtml(key)}">
          <div class="preview-card-key">${escHtml(key)}</div>
          <div class="preview-card-meta">
            selector: ${escHtml(truncate(cfg.selector, 60))}<br>
            frame: ${escHtml(truncate(cfg.frame, 50))}
          </div>
          ${valueHtml}
          ${actionBtn}
        </li>`;
    })
    .join('');

  // Attach click-action listeners
  previewList.querySelectorAll('.btn-click-action').forEach((btn) => {
    btn.addEventListener('click', () => {
      const key = btn.dataset.key;
      const cfg = fields[key];
      if (!cfg) return;
      chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
        if (!tabs || !tabs[0]) return;
        chrome.tabs.sendMessage(tabs[0].id, {
          type:     'CLICK_FIELD',
          selector: cfg.selector,
          frame:    cfg.frame,
        });
      });
    });
  });

  // Attach highlight listeners
  previewList.querySelectorAll('.btn-highlight').forEach((btn) => {
    btn.addEventListener('click', () => {
      const key = btn.dataset.key;
      const cfg = fields[key];
      if (!cfg) return;
      chrome.runtime.sendMessage({
        type:     'HIGHLIGHT_FIELD',
        selector: cfg.selector,
        frame:    cfg.frame,
      });
    });
  });
}

// ── Initial load ──────────────────────────────────────────────────────────

chrome.storage.local.get(['fields', 'mappingActive', 'pending_data', 'workflow_meta', 'repeat_groups'], (result) => {
  renderFields(result.fields || {}, result.repeat_groups || {});
  renderToggleBtn(!!result.mappingActive);
  renderPreview(result.fields || {}, result.pending_data || null);
  const meta = result.workflow_meta || {};
  if (workflowNameInput) workflowNameInput.value = meta.workflow_name || '';
  if (workflowDescInput) workflowDescInput.value = meta.description  || '';
});

// ── Workflow metadata auto-save ───────────────────────────────────────────

function saveWorkflowMeta() {
  chrome.storage.local.set({
    workflow_meta: {
      workflow_name: workflowNameInput ? workflowNameInput.value.trim() : '',
      description:   workflowDescInput ? workflowDescInput.value.trim() : '',
    },
  });
}

if (workflowNameInput) workflowNameInput.addEventListener('input', saveWorkflowMeta);
if (workflowDescInput) workflowDescInput.addEventListener('input', saveWorkflowMeta);

// ── Toggle mapping ────────────────────────────────────────────────────────

toggleBtn.addEventListener('click', () => {
  chrome.runtime.sendMessage({ type: 'TOGGLE_MAPPING' }, (response) => {
    if (response) renderToggleBtn(response.mappingActive);
  });
});

// ── Export JSON ───────────────────────────────────────────────────────────

exportBtn.addEventListener('click', () => {
  chrome.storage.local.get(['fields', 'field_order', 'workflow_meta', 'repeat_groups'], (result) => {
    const fields        = result.fields        || {};
    const meta          = result.workflow_meta || {};
    const repeatGroups  = result.repeat_groups || {};
    const order         = result.field_order   || Object.keys(fields);
    chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
      const target_url = tabs && tabs[0] ? tabs[0].url : '';

      // Build merged fields: inject repeat-group entries (type: "repeat")
      const exportFields = Object.assign({}, fields);
      const exportOrder  = [...order];
      Object.entries(repeatGroups).forEach(([gKey, gVal]) => {
        const subFields = {};
        (gVal.fields || []).forEach((fKey) => {
          if (fields[fKey]) {
            // sub-field click buttons should target the last (new) row
            const sub = Object.assign({}, fields[fKey]);
            if (sub.type === 'click') sub.use_last_match = true;
            subFields[fKey] = sub;
          }
        });
        exportFields[gKey] = { type: 'repeat', fields: subFields };
        if (!exportOrder.includes(gKey)) exportOrder.push(gKey);
      });

      const payload = {
        workflow_name: meta.workflow_name || '',
        description:   meta.description  || '',
        target_url,
        field_order:   exportOrder,
        fields:        exportFields,
      };
      const json = JSON.stringify(payload, null, 2);
      const blob = new Blob([json], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'config.json';
      a.click();
      URL.revokeObjectURL(url);
    });
  });
});

// ── Clear all ─────────────────────────────────────────────────────────────

clearBtn.addEventListener('click', () => {
  if (!confirm('Clear all mapped fields?')) return;
  chrome.runtime.sendMessage({ type: 'CLEAR_FIELDS' }, () => {
    groupMode = false;
    groupPanel.classList.add('hidden');
    renderFields({}, {});
    renderPreview({}, null);
  });
});

// ── Load Data ─────────────────────────────────────────────────────────────

loadDataBtn.addEventListener('click', () => {
  loadDataForm.classList.toggle('hidden');
});

loadDataCancel.addEventListener('click', () => {
  loadDataForm.classList.add('hidden');
  loadDataInput.value = '';
});

loadDataSave.addEventListener('click', () => {
  let parsed;
  try {
    parsed = JSON.parse(loadDataInput.value.trim());
  } catch {
    loadDataInput.style.borderColor = '#dc2626';
    return;
  }
  loadDataInput.style.borderColor = '';
  chrome.storage.local.set({ pending_data: parsed }, () => {
    loadDataForm.classList.add('hidden');
    loadDataInput.value = '';
  });
});

// ── Fill All ──────────────────────────────────────────────────────────────

fillAllBtn.addEventListener('click', () => {
  chrome.storage.local.set({ fill_requested: true }, () => {
    fillAllBtn.textContent = '✓ Requested';
    setTimeout(() => { fillAllBtn.textContent = '▶▶ Fill All'; }, 2000);
  });
});

// ── Live updates ──────────────────────────────────────────────────────────

chrome.storage.onChanged.addListener((changes) => {
  if (changes.fields || changes.pending_data || changes.repeat_groups) {
    chrome.storage.local.get(['fields', 'pending_data', 'repeat_groups'], (result) => {
      if (changes.fields || changes.repeat_groups) {
        renderFields(result.fields || {}, result.repeat_groups || {});
      }
      renderPreview(result.fields || {}, result.pending_data || null);
    });
  }
  if (changes.mappingActive) {
    renderToggleBtn(!!changes.mappingActive.newValue);
  }
});

// ── Group button logic ───────────────────────────────────────────────────────────────────

if (groupBtn) {
  groupBtn.addEventListener('click', () => {
    groupMode = !groupMode;
    groupBtn.textContent = groupMode ? '✖ Cancel Group' : '⊞ Group as Repeat';
    if (groupMode) {
      groupPanel.classList.remove('hidden');
    } else {
      groupPanel.classList.add('hidden');
      groupNameInput.value = '';
    }
    renderFields(_currentFields, _currentGroups);
  });
}

if (groupCancelBtn) {
  groupCancelBtn.addEventListener('click', () => {
    groupMode = false;
    groupBtn.textContent = '⊞ Group as Repeat';
    groupPanel.classList.add('hidden');
    groupNameInput.value = '';
    renderFields(_currentFields, _currentGroups);
  });
}

if (groupConfirmBtn) {
  groupConfirmBtn.addEventListener('click', () => {
    const name = groupNameInput.value.trim();
    if (!name) { groupNameInput.style.borderColor = '#dc2626'; return; }
    groupNameInput.style.borderColor = '';
    const checked = Array.from(
      fieldList.querySelectorAll('.field-select-chk:checked')
    ).map((el) => el.dataset.key);
    if (checked.length < 1) { alert('Select at least one field.'); return; }
    chrome.runtime.sendMessage(
      { type: 'SAVE_REPEAT_GROUP', key: name, fields: checked },
      () => {
        groupMode = false;
        groupBtn.textContent = '⊞ Group as Repeat';
        groupPanel.classList.add('hidden');
        groupNameInput.value = '';
        const updated = Object.assign({}, _currentGroups, { [name]: { fields: checked } });
        renderFields(_currentFields, updated);
      }
    );
  });
}


