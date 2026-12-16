// details.js - picks dates, leave type, times and reason out of a request.
// Pure functions. Anything unsure is left empty: the user checks the real form.

const DAYS = ['sunday', 'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday'];
export const MONTHS = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'];
const MONTH = '(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)';
const WEEKDAY = '(?:(next|last|this|coming) )?(sunday|monday|tuesday|wednesday|thursday|friday|saturday)';

const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const shift = (d, n) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);
const monthIndex = (name) => MONTHS.indexOf(name.slice(0, 3));

/** All dates mentioned, in the order they appear. past = prefer dates already gone. */
export function datesIn(text, today = new Date(), past = false) {
    let q = String(text || '').toLowerCase();
    const found = [];
    const take = (pattern, make) => {
        q = q.replace(new RegExp(pattern, 'g'), (...m) => {
            const at = m[m.length - 2];
            const date = make(m);
            if (date) found.push({ at, date: iso(date) });
            return ' '.repeat(m[0].length); // keep positions for the next patterns
        });
    };
    const inYear = (month, day) => {
        let d = new Date(today.getFullYear(), month, day);
        if (d.getMonth() !== month) return null;
        const half = 183 * 86400000;
        if (!past && today - d > half) d = new Date(today.getFullYear() + 1, month, day);
        if (past && d - today > 0) d = new Date(today.getFullYear() - 1, month, day);
        return d;
    };
    take('\\bday after tomorrow\\b', () => shift(today, 2));
    take('\\b(tomorrow|tmrw|tmr|naaliku|naalaiku|nalaiku)\\b', () => shift(today, 1));
    take('\\byesterday\\b', () => shift(today, -1));
    take('\\b(today|innaiku|inniku)\\b', () => shift(today, 0));
    take('\\b(\\d{4})-(\\d{2})-(\\d{2})\\b', (m) => new Date(+m[1], +m[2] - 1, +m[3]));
    // "7 to 9 dec" / "7-9 december"
    q = q.replace(new RegExp(`\\b(\\d{1,2})(?:st|nd|rd|th)?\\s*(?:to|-|and|till|until)\\s*(\\d{1,2})(?:st|nd|rd|th)?\\s+${MONTH}\\b`, 'g'), (all, a, b, m, at) => {
        const from = inYear(monthIndex(m), +a);
        const to = inYear(monthIndex(m), +b);
        if (from && to) found.push({ at, date: iso(from) }, { at: at + 1, date: iso(to) });
        return ' '.repeat(all.length);
    });
    take(`\\b(\\d{1,2})(?:st|nd|rd|th)?(?: of)?\\s+${MONTH}\\b`, (m) => inYear(monthIndex(m[2]), +m[1]));
    take(`\\b${MONTH}\\s+(\\d{1,2})(?:st|nd|rd|th)?\\b`, (m) => inYear(monthIndex(m[1]), +m[2]));
    take(`\\b${WEEKDAY}\\b`, (m) => {
        const wanted = DAYS.indexOf(m[2]);
        if (past || m[1] === 'last') return shift(today, -(((today.getDay() - wanted + 7) % 7) || 7));
        const ahead = (wanted - today.getDay() + 7) % 7;
        return shift(today, ahead || (m[1] === 'this' ? 0 : 7));
    });
    take('\\bon (?:the )?(\\d{1,2})(?:st|nd|rd|th)\\b', (m) => {
        const d = new Date(today.getFullYear(), today.getMonth(), +m[1]);
        if (!past && d < shift(today, 0)) return new Date(today.getFullYear(), today.getMonth() + 1, +m[1]);
        return d;
    });
    return found.sort((a, b) => a.at - b.at).map((f) => f.date);
}

/** "4 to 5 pm", "16:00-17:30" -> { from: '16:00', to: '17:00' } or null. */
export function timesIn(text) {
    const m = String(text || '').toLowerCase().match(/\b(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm)?\s*(?:to|-|till|until)\s*(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm)?(?![a-z0-9])(?!\s*(?:st|nd|rd|th|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec))/);
    if (!m) return null;
    const hour = (h, mark) => {
        let n = +h;
        if (mark === 'pm' && n < 12) n += 12;
        else if (mark === 'am' && n === 12) n = 0;
        else if (!mark && n >= 1 && n <= 7) n += 12; // office hours: "4" means 4 pm
        return n;
    };
    // "4 to 5 pm": the mark at the end covers the start too, unless that would reverse them
    let start = hour(m[1], m[3] || m[6]);
    const end = hour(m[4], m[6]);
    if (!m[3] && start > end) start = hour(m[1]);
    const clock = (h, min) => (h > 23 || +(min || 0) > 59 ? null : `${String(h).padStart(2, '0')}:${min || '00'}`);
    const from = clock(start, m[2]);
    const to = clock(end, m[5]);
    return from && to && from < to ? { from, to } : null;
}

export function reasonIn(text) {
    const m = String(text || '').match(/(?:\bbecause(?: of)?\b|\bdue to\b|\breason(?: is)?\b:?|\bsince i\b|\bas i\b|,)\s*(.{3,200})$/i);
    if (!m) return '';
    const reason = m[1].replace(/^(i am|i'm|i have|i've|of)\s+/i, '').replace(/[.!]+$/, '').trim();
    return reason ? reason[0].toUpperCase() + reason.slice(1) : '';
}

/**
 * Dates of a leave request: { from, to } when clear, { options: [dates] } when the
 * person must choose ("today or tomorrow"), { days } when only a length was given.
 */
export function leaveDatesIn(text, today = new Date()) {
    const q = String(text || '').toLowerCase();
    const said = [...new Set(datesIn(text, today))]; // in the order they were said
    const dates = [...said].sort();
    const count = q.match(/\b(\d{1,2}|one|two|three|four|five)\s+days?\b/);
    const days = count ? (['one', 'two', 'three', 'four', 'five'].indexOf(count[1]) + 1 || Number(count[1])) : 0;
    if (!dates.length) return { days };
    if (dates.length === 1) {
        const start = new Date(`${dates[0]}T00:00:00`);
        return { from: dates[0], to: days > 1 && days <= 60 ? iso(shift(start, days - 1)) : dates[0] };
    }
    const word = `(?:today|tomorrow|tmrw|tmr|${DAYS.join('|')}|${MONTH}(?:\\s+\\d{1,2})?|\\d{1,2}(?:st|nd|rd|th)?|\\d{4}-\\d{2}-\\d{2})`;
    const joined = new RegExp(`\\b${word}\\s*(?:to|till|until|through|and|&|-)\\s*(?:day after |next |this |coming )?${word}\\b`).test(q);
    if (dates.length !== 2 || !joined) return { options: dates.slice(0, 3) };
    // "monday to wednesday" said on a Monday: next Monday, and the Wednesday after it
    const weekdays = new RegExp(`(?:${DAYS.join('|')})\\s*(?:to|till|until|through|and|&|-)\\s*(?:next |this |coming )?(?:${DAYS.join('|')})`).test(q);
    if (weekdays && said[0] > said[1]) return { from: said[0], to: iso(shift(new Date(`${said[1]}T00:00:00`), 7)) };
    return { from: dates[0], to: dates[1] };
}

export function leaveTypeIn(text) {
    const q = String(text || '').toLowerCase();
    if (/\bcasual\b|\bcl\b/.test(q)) return 'Casual Leave';
    // someone else's illness is not the person's own sick leave: ask instead
    if (!/\b(sick leave|sl)\b/.test(q) && /\b(my|our) (\w+ )?(mother|father|mom|mum|dad|wife|husband|son|daughter|child|kid|baby|brother|sister|parents?|grand\w+|friend|uncle|aunt)\b/.test(q)) return '';
    if (/\bsick\b|\bsl\b|\bfever\b|\bunwell\b|\bnot (feeling )?well\b|\bcold\b|\bheadache\b/.test(q)) return 'Sick Leave';
    if (/\b(ill|flu|migraine|vomiting|food poison(ing|ed)|stomach|not (feeling )?(good|ok|okay)|injur(y|ed)|infection)\b/.test(q)) return 'Sick Leave';
    return '';
}

export const halfDayIn = (text) => /\bhalf[ -]?day\b/i.test(String(text || ''));

export function monthIn(text) {
    const m = String(text || '').toLowerCase().match(new RegExp(`\\b${MONTH}\\b`));
    // "may i ..." is not the month of May
    if (!m || (m[1] === 'may' && !/\b(for|of|in) may\b/i.test(String(text)))) return null;
    return monthIndex(m[1]);
}

// ------------------------------------------------- managers: who and which
const FILLER = new Set(['approve', 'accept', 'grant', 'reject', 'deny', 'decline', 'leave', 'leaves', 'request', 'requests',
    'permission', 'comp', 'off', 'compoff', 'attendance', 'regularization', 'regularisation', 'please', 'pls', 'kindly',
    'the', 'his', 'her', 'their', 'for', 'and', 'can', 'you', 'could', 'what', 'working', 'doing', 'tasks', 'task',
    'workload', 'because', 'due', 'reason', 'sick', 'casual', 'today', 'tomorrow', 'yesterday', 'okay', 'with', 'from',
    'has', 'have', 'does', 'are', 'its', 'this', 'that', 'not', 'enough', 'notice', 'pending', 'all', 'mark', 'move']);

/**
 * Which people in the roster does this sentence name? Matches whole words of first
 * name, last name, full name or employee ID. Returns every best match, so two
 * "Priya"s come back as two and the caller asks which one.
 * roster: Map(id -> { id, name }).
 */
export function resolveEmployeeInTeam(text, roster) {
    const q = String(text || '').toLowerCase().replace(/[’']s\b/g, ' ');
    const words = (q.match(/[a-z0-9]+/g) || []).filter((w) => w.length > 1 && !FILLER.has(w));
    if (!words.length || !roster?.size) return [];
    const idWord = q.match(/\bemp ?0*(\d{1,5})\b/);
    if (idWord) {
        const byId = [...roster.values()].filter((p) => Number(String(p.id).replace(/\D/g, '')) === Number(idWord[1]));
        if (byId.length) return byId;
    }
    const scored = [...roster.values()].map((p) => {
        const parts = String(p.name || '').toLowerCase().match(/[a-z0-9]+/g) || [];
        const hits = words.filter((w) => parts.includes(w)).length;
        return { p, score: hits };
    });
    const best = Math.max(0, ...scored.map((s) => s.score));
    return best ? scored.filter((s) => s.score === best).map((s) => s.p) : [];
}

/** Project phase named in a sentence -> PATCH field, or '' when none is named. */
export function phaseFieldIn(text) {
    const q = String(text || '').toLowerCase();
    if (/\b(phase ?plan|planning|plan phase)\b/.test(q)) return 'phase_plan';
    if (/\b(dev|development|build|coding)\b/.test(q)) return 'development';
    if (/\b(test|testing|qa)\b/.test(q)) return 'testing';
    if (/\b(deploy|deployment|release|go[ -]?live)\b/.test(q)) return 'deployment';
    return '';
}

/** "done" / "in progress" / ... -> one of the Projects page's phase options, or ''. */
export function phaseValueIn(text) {
    const q = String(text || '').toLowerCase();
    if (/\bin[ -]?progress\b|\bstarted\b|\bongoing\b/.test(q)) return 'In Progress';
    if (/\b(done|complete[d]?|finished)\b/.test(q)) return 'Done';
    if (/\b(pending|on hold|blocked)\b/.test(q)) return 'Pending';
    if (/\b(open|to ?do|not started|reopen)\b/.test(q)) return 'Open';
    return '';
}
