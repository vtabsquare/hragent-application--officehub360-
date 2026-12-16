// reasons.js - turns what a person typed into a proper reason for a request.
// Pure functions, no AI call. It only tidies the person's own words: when they
// gave no reason it returns '' and the caller asks, it never makes one up.

const MONTH = '(?:jan|feb|mar|apr|may|jun|jul|aug|sept?|oct|nov|dec)[a-z]*';
const DAY = '(?:mon|tues|wednes|thurs|fri|satur|sun)day';
const WHEN = new RegExp(`\\b(?:(?:on|from|for|by|this|next|coming|starting)\\s+)*(?:the\\s+)?(?:day after tomorrow|today|tomorrow|tmrw|tmr|tonight|yesterday|innaiku|inniku|naalaiku|naaliku|nalaiku|${DAY}|this week|next week|\\d{4}-\\d{2}-\\d{2}|\\d{1,2}(?:st|nd|rd|th)?\\s*(?:to|-|and|till|until)\\s*\\d{1,2}(?:st|nd|rd|th)?\\s+${MONTH}|\\d{1,2}(?:st|nd|rd|th)?\\s+(?:of\\s+)?${MONTH}|${MONTH}\\s+\\d{1,2}(?:st|nd|rd|th)?|(?:\\d+|one|two|three|four|five)\\s+days?|half[ -]?(?:a[ -])?day|full day|morning|afternoon|evening)\\b`, 'gi');
// where the asking starts: "... and I would like to apply", "... need leave", "... can't come"
const ASKING = /(?:^|[\s,.;])(?:(?:and|so|hence|therefore)\s+)?(?:i\s+|we\s+)?(?:(?:would|'d|d)\s+like|wanna|want|need|wish|apply|applying|request|requesting|book|take|taking|raise|can\s+i|could\s+i|may\s+i|please|pls|kindly|(?:can(?:no|')?t|cannot|won'?t|will\s+not|am\s+not|'?m\s+not|not)\s+(?:be\s+)?(?:able\s+to\s+)?(?:come|coming|work|make\s+it|attend))\b/i;
const NOT_A_REASON = /\b(leaves?|apply|permission|comp[ -]?off|day off|time off|sick|casual|late)\b/i;

const tidy = (s) => String(s || '').replace(WHEN, ' ').replace(/\s+([,.])/g, '$1').replace(/\s+/g, ' ')
    .replace(/^[\s,.;:-]+|[\s,.;:!?-]+$/g, '')
    .replace(/(?:\s+(?:and|so|or|but|to|on|for|from|please|pls|till|until))+$/i, '').trim();

/** "im having fever" -> "I am having a fever". '' when nothing usable is left. */
function clause(raw) {
    let s = tidy(raw).replace(/^(?:hi|hello|hey|sir|madam|mam|because|since|as|and|so)\b[\s,]*/i, '');
    if (/^(?:not (?:feeling|well|ok)|feeling|sick|unwell|ill|down with|suffering|having|very|really)\b/i.test(s)) s = `I am ${s}`;
    else if (/^(?:got|have|had)\b/i.test(s)) s = `I ${s}`;
    else if (/^(?:a |an |high |severe |bad |slight )?(?:fever|headache|cold|cough|migraine|flu|stomach)/i.test(s)) s = `I have ${s}`;
    s = s.replace(/\bi'?m\b|\bim\b/gi, 'I am').replace(/\bi'?ve\b|\bive\b/gi, 'I have').replace(/\bi\b/g, 'I').replace(/\bdont\b/gi, 'do not')
        .replace(/\b(have|having|got) (fever|headache|cold|cough|migraine|stomach ?ache|stomach pain)\b/gi, '$1 a $2');
    if (!/^(?:I|my|we|our|there|it|he|she|they|the|a|an)\b/i.test(s)) return '';
    const bare = s.replace(/^I (?:am|have)\s*/i, '');
    if (bare.length < 3 || /\b(?:leave|apply|permission|comp[ -]?off)\b/i.test(s)) return '';
    return s[0].toUpperCase() + s.slice(1, 200);
}

/** A thing or an event: "my sister's wedding", "family function". */
function noun(raw) {
    const s = tidy(raw).replace(/^of\s+/i, '');
    if (s.length < 3 || (NOT_A_REASON.test(s) && s.split(' ').length < 3) || /^(?:me|it|that|this)$/i.test(s)) return '';
    return s.slice(0, 200);
}

/** The reason inside a request: { how: 'clause' | 'due to' | 'for' | 'to', text } or null. */
export function factIn(text) {
    const s = ` ${String(text || '').replace(/[\u2018\u2019]/g, "'").replace(/\s+/g, ' ').trim()}`;
    const found = (how, value) => (value ? { how, text: value } : null);
    const subject = /^(?:i|i'm|im|i've|my|we|our|there|it|he|she|they)\b/i;

    let m = s.match(/\b(?:because of|due to|on account of|owing to)\s+(.+)$/i);
    if (m && noun(m[1])) return found('due to', noun(m[1]));
    m = s.match(/\b(?:because|since|as|reason(?: is)?\s*:?)\s+(.+)$/i);
    if (m) {
        const hit = subject.test(m[1]) ? found('clause', clause(m[1].split(ASKING)[0] || m[1])) : found('due to', noun(m[1]));
        if (hit) return hit;
    }
    const asks = s.match(ASKING);
    const head = asks ? s.slice(0, asks.index) : s;
    const tail = asks ? s.slice(asks.index) : '';
    const before = clause(head);
    if (before) return found('clause', before);

    m = tail.match(/\bto (attend|visit|travel|go|see|meet|accompany|celebrate|pick|drop|move|shift|take (?:my|our|care))\b(.*)$/i);
    if (m) {
        const what = noun(m[1] + m[2]);
        if (what) return found('to', what);
    }
    for (const part of tail.matchAll(/\bfor\s+(?=(.+)$)/gi)) {
        const rest = part[1].split(/[,.;]/)[0];
        if (/^(?:me|sick|casual|leave|a leave|permission|comp)\b/i.test(rest)) continue;
        const what = noun(rest);
        if (what) return found('for', what);
    }
    // "apply leave tomorrow, I have fever" / "... family function"
    const late = tail.match(/(?:[,.;]|\s)\s*((?:i am|i'm|im|i have|i've|my)\b.+)$/i);
    if (late && clause(late[1])) return found('clause', clause(late[1]));
    const comma = tail.match(/[,;]\s*([^,;]+)$/);
    if (comma && !ASKING.test(comma[1]) && noun(comma[1])) return found('due to', noun(comma[1]));
    return null;
}

/** what: "sick leave on 14 Dec". -> "I am not feeling well, so I would like to take sick leave on 14 Dec." */
export function composeReason(fact, what, verb = 'take') {
    if (!fact?.text) return '';
    const ask = `I would like to ${verb} ${what}`;
    return fact.how === 'clause' ? `${fact.text}, so ${ask}.` : `${ask} ${fact.how} ${fact.text}.`;
}
