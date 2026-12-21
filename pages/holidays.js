import {
  getHolidays,
  createHoliday,
  updateHoliday,
  deleteHoliday,
  parseHolidayUpload,
  commitHolidayUpload,
} from "../features/holidaysApi.js";
import { getPageContentHTML } from '../utils.js';
import { renderModal, closeModal } from '../components/modal.js';
import { showToast } from '../components/toast.js';
import { getUserAccessContext } from '../utils/accessControl.js';
import { isEnabled } from '../features/featureFlags.js';
import { holidayIconHTML, HOLIDAY_ICON_CHOICES } from '../utils/holidayIcons.js';
import '../features/holidayBulk.css';

let editId = null;
let canManageHolidays = false;

const HOLIDAY_TYPES = [
  ['public', 'Public'],
  ['national', 'National'],
  ['festival', 'Festival'],
  ['optional', 'Optional'],
  ['company', 'Company'],
];
const typeLabel = (t) => (HOLIDAY_TYPES.find(([k]) => k === String(t || '').toLowerCase()) || HOLIDAY_TYPES[0])[1];

const esc = (v) =>
  String(v ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');

const optionList = (pairs, selected) =>
  pairs.map(([v, l]) => `<option value="${esc(v)}" ${String(selected ?? '') === v ? 'selected' : ''}>${esc(l)}</option>`).join('');

const renderHolidayModal = (data = null) => {
  if (!canManageHolidays) {
    showToast('Only admin can modify holidays', 'warning');
    return;
  }
  const isEdit = !!data;

  const modalBody = `
    <div class="modal-form modern-form holiday-form">
      <div class="form-section">
        <div class="form-section-header">
          <div>
            <p class="form-eyebrow">HOLIDAYS</p>
            <h3>${isEdit ? 'Edit holiday' : 'Add new holiday'}</h3>
          </div>
        </div>
        <div class="form-grid two-col">
          <div class="form-field">
            <label class="form-label" for="holiday-date">Holiday Date <span class="required">*</span></label>
            <input class="input-control" type="date" id="holiday-date" value="${data?.crc6f_date?.split('T')[0] || ''}" required />
          </div>
          <div class="form-field">
            <label class="form-label" for="holiday-name">Holiday Name <span class="required">*</span></label>
            <input class="input-control" type="text" id="holiday-name" value="${esc(data?.crc6f_holidayname || '')}" placeholder="e.g., Independence Day" maxlength="100" required />
          </div>
          <div class="form-field">
            <label class="form-label" for="holiday-type">Type</label>
            <select class="input-control" id="holiday-type">${optionList(HOLIDAY_TYPES, data?.crc6f_holidaytype || 'public')}</select>
          </div>
          <div class="form-field">
            <label class="form-label" for="holiday-location">Applicable location</label>
            <input class="input-control" type="text" id="holiday-location" value="${esc(data?.crc6f_location || 'All')}" maxlength="100" placeholder="All" />
          </div>
          <div class="form-field" style="grid-column:1/-1">
            <label class="form-label" for="holiday-description">Description</label>
            <textarea class="input-control" id="holiday-description" rows="2" maxlength="500">${esc(data?.crc6f_description || '')}</textarea>
          </div>
          <div class="form-field" style="grid-column:1/-1">
            <label class="form-label" for="holiday-icon">Calendar icon</label>
            <select class="input-control" id="holiday-icon">${optionList(HOLIDAY_ICON_CHOICES, data?.crc6f_iconkey || '')}</select>
          </div>
        </div>
      </div>
    </div>
  `;

  renderModal(
    isEdit ? 'Edit Holiday' : 'Add New Holiday',
    modalBody,
    'save-holiday-btn',
    'normal',
    isEdit ? 'Update' : 'Save'
  );

  setTimeout(() => {
    const form = document.getElementById('modal-form');
    if (form) {
      form.addEventListener('submit', handleSaveHoliday);
    }
  }, 50);
};

const handleSaveHoliday = async (event) => {
  event.preventDefault();

  if (!canManageHolidays) {
    showToast('Only admin can modify holidays', 'warning');
    return;
  }

  const date = document.getElementById('holiday-date')?.value?.trim();
  const name = document.getElementById('holiday-name')?.value?.trim();

  if (!date || !name) {
    showToast('Please fill in all required fields', 'warning');
    return;
  }

  if (name.length > 100) {
    showToast('Holiday name must be 100 characters or fewer', 'warning');
    return;
  }

  const payload = {
    crc6f_date: date,
    crc6f_holidayname: name,
    crc6f_holidaytype: document.getElementById('holiday-type')?.value || 'public',
    crc6f_location: document.getElementById('holiday-location')?.value?.trim() || 'All',
    crc6f_description: document.getElementById('holiday-description')?.value?.trim() || '',
    crc6f_iconkey: document.getElementById('holiday-icon')?.value || '',
  };

  try {
    document.getElementById('save-holiday-btn').disabled = true;

    if (editId) {
      await updateHoliday(editId, payload);
      showToast('Holiday updated successfully', 'success');
    } else {
      await createHoliday(payload);
      showToast('Holiday added successfully', 'success');
    }

    closeModal();
    editId = null;
    await loadHolidays();
  } catch (err) {
    console.error('Failed to save holiday:', err);
    showToast(err?.message || 'Failed to save holiday', 'error');
    document.getElementById('save-holiday-btn').disabled = false;
  }
};

const handleDeleteHoliday = async (id) => {
  if (!canManageHolidays) {
    showToast('Only admin can modify holidays', 'warning');
    return;
  }

  const confirmed = confirm('Are you sure you want to delete this holiday?');
  if (!confirmed) return;

  try {
    await deleteHoliday(id);
    showToast('Holiday deleted successfully', 'success');
    await loadHolidays();
  } catch (err) {
    console.error('Failed to delete holiday:', err);
    showToast(err?.message || 'Failed to delete holiday', 'error');
  }
};

const loadHolidays = async () => {
  const tbody = document.getElementById('holidays-tbody');
  if (!tbody) return;

  try {
    tbody.innerHTML = '<tr><td colspan="5" class="placeholder-text">Loading holidays...</td></tr>';

    const holidays = await getHolidays();
    tbody.innerHTML = '';

    if (!holidays || holidays.length === 0) {
      tbody.innerHTML = '<tr><td colspan="5" class="placeholder-text">No holidays found. Add your first holiday!</td></tr>';
      return;
    }

    // Sort holidays by date
    holidays.sort((a, b) => new Date(a.crc6f_date) - new Date(b.crc6f_date));

    holidays.forEach((h) => {
      const row = document.createElement('tr');
      const date = new Date(h.crc6f_date);
      const formattedDate = date.toLocaleDateString('en-IN', {
        day: '2-digit',
        month: 'short',
        year: 'numeric'
      });
      const dayName = date.toLocaleDateString('en-IN', { weekday: 'long' });
      const monthDay = date.getDate();
      const month = date.toLocaleDateString('en-IN', { month: 'short' });

      row.innerHTML = `
        <td>
          <div class="holiday-date-cell">
            <div class="holiday-date-badge">
              <div class="holiday-date-day">${monthDay}</div>
              <div class="holiday-date-month">${month}</div>
            </div>
            <div class="holiday-date-info">
              <div class="holiday-date-full">${formattedDate}</div>
              <div class="holiday-date-weekday">${dayName}</div>
            </div>
          </div>
        </td>
        <td class="holiday-name-cell" title="${esc(h.crc6f_description || h.crc6f_holidayname)}">
          ${holidayIconHTML(h)}
          ${esc(h.crc6f_holidayname)}
        </td>
        <td><span class="hb-type hb-type-${esc(String(h.crc6f_holidaytype || 'public').toLowerCase())}">${typeLabel(h.crc6f_holidaytype)}</span></td>
        <td>${esc(h.crc6f_location || 'All')}</td>
        <td class="holiday-actions-cell">
          ${canManageHolidays ? `
          <button class="icon-btn holiday-edit-btn" title="Edit" data-id="${h.crc6f_hr_holidaysid}">
            <i class="fa-solid fa-pen-to-square"></i>
          </button>
          <button class="icon-btn holiday-delete-btn" title="Delete" data-id="${h.crc6f_hr_holidaysid}">
            <i class="fa-solid fa-trash"></i>
          </button>
          ` : '<span>-</span>'}
        </td>
      `;
      tbody.appendChild(row);
    });

    // Attach admin-only event listeners
    if (canManageHolidays) {
      document.querySelectorAll('.holiday-edit-btn').forEach((btn) => {
        btn.addEventListener('click', (e) => {
          const id = e.currentTarget.dataset.id;
          const record = holidays.find((h) => h.crc6f_hr_holidaysid === id);
          editId = id;
          renderHolidayModal(record);
        });
      });

      document.querySelectorAll('.holiday-delete-btn').forEach((btn) => {
        btn.addEventListener('click', (e) => {
          const id = e.currentTarget.dataset.id;
          handleDeleteHoliday(id);
        });
      });
    }
  } catch (err) {
    console.error('Failed to load holidays:', err);
    tbody.innerHTML = '<tr><td colspan="5" class="placeholder-text error-message">Failed to load holidays. Please try again.</td></tr>';
  }
};

// ---------------------------------------------------------------- 18 plan P8: bulk upload
const ACCEPT = '.csv,.xlsx,.xls,.png,.jpg,.jpeg,.pdf';
const MAX_BYTES = 5 * 1024 * 1024;
let bulk = null; // { rows, source_type, file_name }

const ACTION_LABEL = { create: 'Create', update: 'Update', skip: 'Skip' };

function rowProblem(r) {
  if (!r.name) return 'Holiday name is missing.';
  if (!r.date) return 'Holiday date is missing.';
  if (!/^\d{4}-\d{2}-\d{2}$/.test(r.date)) return 'Use a real date.';
  const dup = bulk.rows.find((o) => o !== r && o.action !== 'skip' && o.date === r.date);
  if (dup && r.action !== 'skip') return `Same date as row ${dup.row}.`;
  return '';
}

function isPast(r) {
  const today = new Date();
  const iso = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`;
  return r.date && r.date < iso;
}

function bulkSummaryHTML() {
  const count = (a) => bulk.rows.filter((r) => r.action === a).length;
  const blocked = bulk.rows.filter((r) => r.action !== 'skip' && (rowProblem(r) || (isPast(r) && !r.allow_past))).length;
  return `
    <span class="hb-chip create">${count('create')} to create</span>
    <span class="hb-chip update">${count('update')} to update</span>
    <span class="hb-chip skip">${count('skip')} skipped</span>
    ${blocked ? `<span class="hb-chip error">${blocked} need fixing</span>` : ''}`;
}

function bulkRowHTML(r, i) {
  const problem = rowProblem(r);
  const past = isPast(r);
  const existing = r.existing
    ? `<div class="hb-existing" title="Already saved on this date">Now: ${esc(r.existing.name)} · ${typeLabel(r.existing.type)} · ${esc(r.existing.location || 'All')}${r.unchanged ? ' (same)' : ''}</div>`
    : '';
  const actions = r.exists ? ['update', 'skip'] : ['create', 'skip'];
  return `
    <tr class="${problem && r.action !== 'skip' ? 'hb-bad' : ''} ${r.action === 'skip' ? 'hb-skip' : ''}" data-i="${i}">
      <td class="hb-rownum">${esc(r.row)}</td>
      <td><input class="input-control hb-in" data-f="name" value="${esc(r.name)}" maxlength="100" aria-label="Holiday name, row ${esc(r.row)}" />${existing}</td>
      <td><input class="input-control hb-in" data-f="date" type="date" value="${esc(r.date || '')}" aria-label="Date, row ${esc(r.row)}" />
        ${!r.date && r.date_input ? `<div class="hb-err">Read: “${esc(r.date_input)}”</div>` : ''}
        ${past ? `<label class="hb-past"><input type="checkbox" class="hb-allow-past" ${r.allow_past ? 'checked' : ''}/> Past date, save anyway</label>` : ''}</td>
      <td><select class="input-control hb-in" data-f="type" aria-label="Type, row ${esc(r.row)}">${optionList(HOLIDAY_TYPES, r.type)}</select></td>
      <td><input class="input-control hb-in" data-f="location" value="${esc(r.location || 'All')}" maxlength="100" aria-label="Location, row ${esc(r.row)}" /></td>
      <td><input class="input-control hb-in" data-f="description" value="${esc(r.description || '')}" maxlength="500" aria-label="Description, row ${esc(r.row)}" /></td>
      <td>
        <select class="input-control hb-action" aria-label="Action, row ${esc(r.row)}">${actions.map((a) => `<option value="${a}" ${r.action === a ? 'selected' : ''}>${ACTION_LABEL[a]}</option>`).join('')}</select>
        ${problem && r.action !== 'skip' ? `<div class="hb-err">${esc(problem)}</div>` : ''}
      </td>
    </tr>`;
}

function drawBulkPreview() {
  const box = document.getElementById('hb-preview');
  if (!box || !bulk) return;
  box.innerHTML = `
    <div class="hb-preview-head">
      <div class="hb-summary" id="hb-summary">${bulkSummaryHTML()}</div>
      <div class="hb-preview-tools">
        <button type="button" class="btn btn-secondary btn-sm" id="hb-select-valid">Select all valid</button>
        <button type="button" class="btn btn-secondary btn-sm" id="hb-skip-all">Skip all</button>
      </div>
    </div>
    <p class="hb-note">Holidays already saved on a date are set to <strong>Skip</strong>. Choose <strong>Update</strong> only if the new details should replace them. Nothing is deleted.</p>
    <div class="hb-table-wrap">
      <table class="table hb-table">
        <thead><tr><th>Row</th><th>Holiday name</th><th>Date</th><th>Type</th><th>Location</th><th>Description</th><th>Action</th></tr></thead>
        <tbody>${bulk.rows.map(bulkRowHTML).join('')}</tbody>
      </table>
    </div>`;

  box.querySelectorAll('tr[data-i]').forEach((tr) => {
    const r = bulk.rows[Number(tr.dataset.i)];
    tr.querySelectorAll('.hb-in').forEach((el) => {
      el.addEventListener('change', () => {
        r[el.dataset.f] = el.value.trim();
        if (el.dataset.f === 'date') r.allow_past = false;
        drawBulkPreview();
      });
    });
    tr.querySelector('.hb-action')?.addEventListener('change', (e) => {
      r.action = e.target.value;
      drawBulkPreview();
    });
    tr.querySelector('.hb-allow-past')?.addEventListener('change', (e) => {
      r.allow_past = e.target.checked;
      document.getElementById('hb-summary').innerHTML = bulkSummaryHTML();
      updateCommitButton();
    });
  });
  document.getElementById('hb-select-valid')?.addEventListener('click', () => {
    bulk.rows.forEach((r) => {
      if (!r.exists && !rowProblem({ ...r, action: 'create' })) r.action = 'create';
    });
    drawBulkPreview();
  });
  document.getElementById('hb-skip-all')?.addEventListener('click', () => {
    bulk.rows.forEach((r) => {
      r.action = 'skip';
    });
    drawBulkPreview();
  });
  updateCommitButton();
}

function updateCommitButton() {
  const btn = document.getElementById('hb-commit');
  if (!btn || !bulk) return;
  const chosen = bulk.rows.filter((r) => r.action !== 'skip');
  const blocked = chosen.some((r) => rowProblem(r) || (isPast(r) && !r.allow_past));
  btn.disabled = !chosen.length || blocked;
  btn.textContent = chosen.length ? `Save ${chosen.length} ${chosen.length === 1 ? 'holiday' : 'holidays'}` : 'Nothing to save';
  btn.title = blocked ? 'Fix the rows marked in red, tick past dates, or set them to Skip.' : '';
}

async function handleBulkFile(file) {
  const status = document.getElementById('hb-status');
  const setStatus = (html, cls = '') => {
    if (status) {
      status.className = `hb-status ${cls}`;
      status.innerHTML = html;
    }
  };
  if (!file) return;
  const ext = `.${String(file.name).split('.').pop().toLowerCase()}`;
  if (!ACCEPT.split(',').includes(ext)) return setStatus('Upload a .csv, .xlsx, .png, .jpg or .pdf file.', 'error');
  if (file.size > MAX_BYTES) return setStatus('The file is larger than 5 MB.', 'error');
  const year = document.getElementById('hb-year')?.value;
  const picture = ['.png', '.jpg', '.jpeg', '.pdf'].includes(ext);
  setStatus(`<i class="fa-solid fa-spinner fa-spin"></i> ${picture ? 'Reading the list from the picture…' : 'Reading the file…'}`);
  try {
    const out = await parseHolidayUpload(file, year);
    bulk = { rows: out.rows.map((r) => ({ ...r, allow_past: false })), source_type: out.source_type, file_name: out.file_name };
    setStatus(`<i class="fa-solid fa-file-circle-check"></i> ${esc(out.file_name)}: ${out.rows.length} ${out.rows.length === 1 ? 'row' : 'rows'} found. Check them below; nothing is saved yet.`, 'ok');
    drawBulkPreview();
  } catch (err) {
    bulk = null;
    document.getElementById('hb-preview').innerHTML = '';
    setStatus(esc(err.message), 'error');
    updateCommitButton();
  }
}

function renderBulkUploadModal() {
  if (!canManageHolidays) return;
  bulk = null;
  const thisYear = new Date().getFullYear();
  const body = `
    <div class="hb-modal">
      <div class="hb-top">
        <label class="hb-drop" id="hb-drop" tabindex="0">
          <input type="file" id="hb-file" accept="${ACCEPT}" hidden />
          <i class="fa-solid fa-cloud-arrow-up"></i>
          <strong>Drop the holiday list here or click to choose</strong>
          <span>CSV, Excel (.xlsx), picture (.png, .jpg) or PDF, up to 5 MB. The file is only read, never stored.</span>
        </label>
        <div class="hb-side">
          <label class="form-label" for="hb-year">Year for this list</label>
          <input class="input-control" id="hb-year" type="number" min="2000" max="2100" value="${thisYear + (new Date().getMonth() === 11 ? 1 : 0)}" />
          <small>Used when a date in the file has no year.</small>
          <a class="hb-template" href="/holiday_template.csv" download="holiday_template.csv"><i class="fa-solid fa-download"></i> Download template</a>
        </div>
      </div>
      <div class="hb-status" id="hb-status" role="status" aria-live="polite"></div>
      <div id="hb-preview"></div>
    </div>`;
  renderModal(
    'Bulk upload holidays',
    body,
    [
      { id: 'hb-cancel', text: 'Cancel', className: 'btn-secondary modal-close-btn' },
      { id: 'hb-commit', text: 'Nothing to save', className: 'btn-primary' },
    ],
    'large',
    'Save',
    null,
    { closeOnOutside: false } // plan 20 (4.7): a stray click must not lose the uploaded preview
  );

  const input = document.getElementById('hb-file');
  const drop = document.getElementById('hb-drop');
  document.getElementById('hb-commit').disabled = true;
  input?.addEventListener('change', () => handleBulkFile(input.files?.[0]));
  drop?.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      input?.click();
    }
  });
  ['dragenter', 'dragover'].forEach((ev) =>
    drop?.addEventListener(ev, (e) => {
      e.preventDefault();
      drop.classList.add('over');
    })
  );
  ['dragleave', 'drop'].forEach((ev) =>
    drop?.addEventListener(ev, (e) => {
      e.preventDefault();
      drop.classList.remove('over');
    })
  );
  drop?.addEventListener('drop', (e) => handleBulkFile(e.dataTransfer?.files?.[0]));
  document.getElementById('hb-cancel')?.addEventListener('click', () => closeModal());

  document.getElementById('hb-commit')?.addEventListener('click', async (e) => {
    e.preventDefault();
    if (!bulk) return;
    const btn = e.currentTarget;
    btn.disabled = true;
    btn.textContent = 'Saving…';
    try {
      const rows = bulk.rows.map((r) => ({
        row: r.row,
        name: r.name,
        date: r.date,
        type: r.type,
        location: r.location,
        description: r.description,
        action: r.action,
        allow_past: Boolean(r.allow_past),
      }));
      const out = await commitHolidayUpload(rows, bulk.source_type, bulk.file_name);
      closeModal();
      bulk = null;
      const notSaved = (out.results || []).filter((r) => r.action === 'skip' && r.reason && r.reason !== 'Skipped.');
      showToast(
        `Holidays saved: ${out.created} created, ${out.updated} updated, ${out.skipped} skipped.${notSaved.length ? ` ${notSaved.length} could not be saved (${notSaved[0].reason})` : ''}`,
        notSaved.length ? 'warning' : 'success',
        8000
      );
      if (out.columns_saved === false) {
        showToast('Type, location and description were not saved: run the 018 database update first.', 'warning', 9000);
      }
      await loadHolidays();
    } catch (err) {
      showToast(err?.message || 'The holidays could not be saved.', 'error', 8000);
      updateCommitButton();
    }
  });
}

export async function renderHolidaysPage() {
  const { isAdmin } = getUserAccessContext();
  canManageHolidays = Boolean(isAdmin);

  const controls = `
    <div class="employee-controls">
      <div class="employee-control-actions">
        ${canManageHolidays && isEnabled('HOLIDAY_BULK_UPLOAD') ? '<button id="bulk-holiday-btn" class="btn btn-secondary"><i class="fa-solid fa-file-arrow-up"></i> BULK UPLOAD</button>' : ''}
        ${canManageHolidays ? '<button id="add-holiday-btn" class="btn btn-primary"><i class="fa-solid fa-plus"></i> ADD HOLIDAY</button>' : ''}
      </div>
    </div>
  `;

  const content = `
    <div class="card">
      <div class="holidays-table-container">
        <table class="table">
          <thead>
            <tr>
              <th>Date</th>
              <th>Holiday Name</th>
              <th>Type</th>
              <th>Location</th>
              <th class="holiday-actions-header">Actions</th>
            </tr>
          </thead>
          <tbody id="holidays-tbody">
            <tr><td colspan="5" class="placeholder-text">Loading holidays...</td></tr>
          </tbody>
        </table>
      </div>
    </div>
  `;

  document.getElementById('app-content').innerHTML = getPageContentHTML('Holidays Management', content, controls);

  // Attach event listeners
  document.getElementById('add-holiday-btn')?.addEventListener('click', () => {
    editId = null;
    renderHolidayModal();
  });
  document.getElementById('bulk-holiday-btn')?.addEventListener('click', renderBulkUploadModal);

  await loadHolidays();
}
