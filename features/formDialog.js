// formDialog.js - one small form in a proper popup. Used wherever someone has to type a reason, pick a date or
// change a value before something is saved (16 plan: no more browser input boxes).
import './adminPanels.css';

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
let seq = 0;

function control(f, id) {
    const common = `id="${id}" name="${esc(f.name)}" class="input-control" ${f.required ? 'required' : ''}`;
    if (f.type === 'select') {
        return `<select ${common}>${f.options.map((o) => {
            const [value, label] = Array.isArray(o) ? o : [o, o];
            return `<option value="${esc(value)}" ${String(value) === String(f.value ?? '') ? 'selected' : ''}>${esc(label)}</option>`;
        }).join('')}</select>`;
    }
    if (f.type === 'textarea') return `<textarea ${common} rows="3" maxlength="${f.max || 500}" placeholder="${esc(f.placeholder || '')}">${esc(f.value || '')}</textarea>`;
    return `<input ${common} type="${f.type || 'text'}" value="${esc(f.value ?? '')}" ${f.min ? `min="${esc(f.min)}"` : ''} maxlength="200" placeholder="${esc(f.placeholder || '')}">`;
}

/**
 * fields: [{ name, label, type, value, options, required, min, placeholder }]
 * onSubmit(values) may be async; when it throws, the message is shown and the popup stays open with what was typed.
 * Resolves with the values, or null when the person closed it.
 */
export function formDialog({ title, message = '', fields = [], submit = 'Save', danger = false, onSubmit }) {
    const n = ++seq;
    const dialog = document.createElement('dialog');
    dialog.className = 'ap-dialog';
    dialog.setAttribute('aria-labelledby', `fd-title-${n}`);
    dialog.innerHTML = `<form method="dialog" novalidate>
        <h2 id="fd-title-${n}">${esc(title)}</h2>${message ? `<p>${esc(message)}</p>` : ''}
        ${fields.map((f, i) => `<div class="ap-field"><label for="fd-${n}-${i}">${esc(f.label)}${f.required ? '' : ' <small>(optional)</small>'}</label>${control(f, `fd-${n}-${i}`)}</div>`).join('')}
        <p class="ap-error" role="alert" hidden></p>
        <div class="ap-actions"><button type="button" class="btn btn-secondary" data-fd="cancel">Cancel</button><button type="submit" class="btn ${danger ? 'btn-danger' : 'btn-primary'}">${esc(submit)}</button></div></form>`;
    document.body.appendChild(dialog);
    // the app and the assistant both listen for clicks on the body; a click in here is only ours
    dialog.addEventListener('click', (e) => e.stopPropagation());
    dialog.showModal();
    return new Promise((resolve) => {
        let result = null;
        let busy = false;
        const form = dialog.querySelector('form');
        const error = dialog.querySelector('.ap-error');
        const fail = (text) => { error.textContent = text; error.hidden = false; };
        dialog.querySelector('[data-fd="cancel"]').onclick = () => { if (!busy) dialog.close(); };
        dialog.addEventListener('cancel', (e) => { if (busy) e.preventDefault(); });
        form.addEventListener('submit', async (e) => {
            e.preventDefault();
            if (busy) return;
            const values = Object.fromEntries(fields.map((f) => [f.name, String(form.elements[f.name].value || '').trim()]));
            const missing = fields.find((f) => f.required && !values[f.name]);
            if (missing) { fail(`Please fill in: ${missing.label}.`); form.elements[missing.name].focus(); return; }
            const button = form.querySelector('[type="submit"]');
            busy = true; button.disabled = true; error.hidden = true;
            try {
                if (onSubmit) await onSubmit(values);
                result = values;
                dialog.close();
            } catch (err) {
                fail(err.message || 'That could not be saved. Please try again.');
            } finally { busy = false; button.disabled = false; }
        });
        dialog.addEventListener('close', () => { dialog.remove(); resolve(result); });
    });
}

export const askReason = (title, { message = '', submit = 'Reject', onSubmit } = {}) => formDialog({
    title, message, submit, danger: submit === 'Reject', onSubmit,
    fields: [{ name: 'reason', label: 'Reason', type: 'textarea', required: true, placeholder: 'The person will see this' }],
});
