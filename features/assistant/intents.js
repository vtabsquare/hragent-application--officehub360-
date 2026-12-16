// intents.js - works out what a typed sentence is asking, without any AI call.
// Pure functions only. Returns null when unsure, so the existing chat answers.
import { MONTHS, monthIn } from './details.js';

const clean = (text) => String(text || '').toLowerCase().replace(/[’']/g, "'").replace(/[?!.,]+/g, ' ').replace(/\s+/g, ' ').trim();

const QUESTION = /^(did|have|has|when|what|which|am|is|was|were|how many|how much|how long|do i have)\b/;
const OTHERS = /\b(his|her|their|team|teammates?|colleagues?|everyone|everybody|someone else|all employees)\b|\b(?!(?:today|yesterday|tomorrow|week|month|what|where|who|how|it|that|there|here|let)'s)[a-z]+'s (leave|attendance|salary|task|timesheet|hours)/;
const DOMAIN = /\b(leaves?|attendance|tasks?|timesheet|hours|salary|check(ed)?[ -]?in|projects?)\b/;

// 'today' | 'yesterday' | 'week' | 'lastweek' | 'month' (this month) | 'lastmonth' | 'jan'..'dec' (that month, most recent)
export const periodOf = (text) => {
    const q = clean(text);
    if (/\byesterday\b/.test(q)) return 'yesterday';
    if (/\blast week\b/.test(q)) return 'lastweek';
    if (/\bweek(ly)?\b/.test(q)) return 'week';
    if (/\blast month\b/.test(q)) return 'lastmonth';
    const named = monthIn(q);
    if (named !== null) return MONTHS[named];
    if (/\bmonth(ly)?\b/.test(q)) return 'month';
    return 'today';
};

// "I'm not feeling well", "i have fever" (about themselves), "I can't come tomorrow", "take tomorrow off"
const UNWELL = /\b(?:not (?:feeling )?(?:well|good|ok|okay)|unwell|fever|flu|migraine|vomiting|food poison(?:ing|ed)|down with)\b|\bi(?:'m| am|m)? (?:feeling |very |really )*(?:sick|ill)\b/;
const DAY_WORD = '(?:today|tomorrow|tmrw|monday|tuesday|wednesday|thursday|friday|saturday)';
const ABSENT = new RegExp(`\\b(?:can'?t|cannot|won'?t|will not|unable to|not able to|not)\\s+(?:be able to |be )?(?:come|coming|make it|attend)\\b.*\\b(?:${DAY_WORD}|office|work)\\b|\\b(?:take|need|want|get)\\b.{0,20}\\b(?:day|${DAY_WORD})\\s+off\\b`);
// asking for one's own leave, even when the reason mentions somebody else ("my mother is ill, taking her ...")
const OWN_LEAVE = /\b(?:apply|take|need|request|book|want)\b(?! to (?:see|know|check|view)\b).{0,40}\bleave\b/;
const ABOUT_OTHERS = /\b(?:his|her|their|team|everyone|\w+'s) (?:sick |casual |pending )?leaves?\b|\bleaves?\b.{0,12}\b(?:of|for) (?:him|her|them|emp)\b/;

/** Requests to change something. Each one asks the user before doing it. */
function actionOf(q) {
    const asking = QUESTION.test(q);
    if (/\bcancel\b.*\bleave\b/.test(q)) return 'cancel_leave';
    if (/\bsubmit\b.*\btime ?sheet\b/.test(q) && !asking) return 'submit_timesheet';
    if (/\bsubmit\b.*\battendance\b/.test(q) && !asking) return 'submit_attendance';
    if (/\b(?:forgot|missed|did ?n'?t|not)\b.{0,12}\b(?:check|clock|punch)(?:ed)?[ -]?(?:in|out)\b/.test(q) && /\byesterday\b|\blast\b|\bon \w+day\b/.test(q)) return 'past_attendance';
    if (asking) return null;
    if (/^(?:i'?m|i am) (?:going to be |gonna be )?(?:away|off)\b/.test(q)) return 'away';
    if (/\b(check|clock|punch)[ -]?(me )?(in|out)\b/.test(q) && !/\b(time|late)\b/.test(q)) {
        return /\b(check|clock|punch)[ -]?(me )?out\b/.test(q) ? 'check_out' : 'check_in';
    }
    if (/^(please |can you |could you )?(start|stop|pause|resume)\b.*\b(task|timer)\b/.test(q)) return 'task_timer';
    // same verbs followed directly by a task's own name ("start python meet"), with no
    // literal "task"/"timer" word - common enough that it shouldn't need the AI interpreter
    if (/^(please |can you |could you )?(start|stop|pause|resume|play)\b\s*(running\s+)?\w+/.test(q)
        && !/\b(leave|attendance|permission|comp[ -]?off|timesheet|day|checked?[ -]?in|checked?[ -]?out)\b/.test(q)) return 'task_timer';
    const wants = /\b(apply|request|raise|take|need|want|book)\b/.test(q);
    if (wants && /\bcomp(ensatory)?[ -]?off\b/.test(q)) return 'apply_compoff';
    if (/\bworked\b.*\b(sunday|saturday|holiday|weekend|day off)\b/.test(q)) return 'apply_compoff';
    if (/\b(extend|push|postpone|move)\b.*\b(due date|deadline)\b|\bmore time\b/.test(q)) return 'more_time';
    if (/\b(create|add|request|raise|need)\b.{0,15}\b(new )?task\b/.test(q)) return 'request_task';
    if (/^(please |can you |could you )?(mark|set|complete|finish)\b.*\b(task|it)\b.*\b(done|completed?|finished)\b|\bmark my task as done\b/.test(q)) return 'mark_task_done';
    if (/\b(log|add|record)\b.{0,20}\b(\d+(?:\.\d+)?)\s*(hours?|hrs?|h|minutes?|mins?|m)\b/.test(q)) return 'log_hours';
    if (/\b(i'?m|i am|got)\s+blocked\b|\bblocked on\b/.test(q)) return 'report_blocker';
    if (/\b(laptop|mouse|keyboard|monitor|charger|headset|system|pc|asset|printer)\b.*\b(not working|broken|issue|problem|fault|damaged|dead)\b/.test(q)) return 'asset_fault';
    if (/\b(work from home|wfh)\b/.test(q)) return 'wfh_request';
    if (wants && /\bpermission\b/.test(q)) return 'apply_permission';
    if (/\b(?:will|'ll|going to|gonna|might|may)\b.{0,12}\b(?:be|come|reach|arrive)\b.{0,12}\blate\b|\b(?:coming|reaching) late\b|\b(?:need|have|want) to (?:leave|go)(?: \w+)? early\b|\bleaving early\b/.test(q)) return 'apply_permission';
    if (wants && /\bleave\b/.test(q) && !/\b(balance|status|history)\b/.test(q)) return 'apply_leave';
    if (wants && /\b(sick|casual)\b/.test(q) && !/\b(balance|status|history)\b/.test(q)) return 'apply_leave';
    if (UNWELL.test(q) && !/\b(?:my|our|his|her|their)\b/.test(q)) return 'apply_leave';
    if (ABSENT.test(q)) return 'apply_leave';
    return null;
}

const QUESTIONS = [
    ['holiday', /\bholidays?\b/],
    ['leave_status', /\bleave\b.*\b(approved?|rejected?|status|pending|history)\b|\b(approved?|rejected?|status|pending)\b.*\bleaves?\b|^(show |view )?my leaves$/],
    ['leave_balance', /\bleaves?\b.*\b(balance|left|remaining|available)\b|\b(balance|how many)\b.*\b(leaves?|comp[ -]?off)\b|\bcomp[ -]?off\b.*\b(balance|left)\b/],
    ['timesheet', /\btime ?sheets?\b/],
    ['due', /\boverdue\b|\bdeadlines?\b|\bdue\b|\b(my|pending|open) tasks?\b|\btasks?\b.*\b(do i have|pending|list)\b/],
    ['running', /\b(which|what|current|running|active)\b.*\b(task|timer)\b|\b(task|timer)\b.*\brunning\b|\bworking on\b/],
    ['late', /\blate\b/],
    ['month', /\battendance\b|\b(days?)\b.*\b(present|absent)\b/],
    ['hours', /\bhours?\b|\bhow long\b.*\bwork|\btime\b.*\b(logged|worked)\b|\b(when did i|what time did i)\b.*\b(check|come)|\bam i checked[ -]?in\b|\b(did|have) i check(ed)?[ -]?(in|out)\b/],
    ['projects', /\bprojects?\b/],
];

const FOLLOWABLE = new Set(['hours', 'timesheet', 'month']); // answers that change with the period

/** "And last month?" / "and november?" after an hours, timesheet or month answer. No AI needed. */
export function followUp(text, previous) {
    const q = clean(text);
    if (!previous || !FOLLOWABLE.has(previous.name)) return null;
    const monthName = `(?:${MONTHS.join('|')})(?:uary|ruary|ch|il|e|y|ust|tember|ober|ember)?`;
    const match = q.match(new RegExp(`^(?:and |what about |how about )?(?:for )?(today|yesterday|this week|last week|this month|last month|${monthName})$`));
    if (!match) return null;
    const period = periodOf(match[1]);
    if (previous.name === 'timesheet' && !['week', 'lastweek'].includes(period) && match[1] !== 'this week') return null;
    return { name: previous.name, period };
}

// ------------------------------------------------ team / org (managers only)
// Only consulted when the session's scope is 'team' or 'org', so L1 detection
// below is exactly what it was. Whether the role may use the intent found is
// decided afterwards by roleCapabilities.refusalFor().
const MINE = /\bmy (own )?(leaves?|leave requests?|requests?|comp[ -]?offs?|permissions?|timesheets?|attendance|tasks?|hours|balance|projects?)\b/;
const NOT_NAMES = new Set(['i', 'he', 'she', 'they', 'we', 'you', 'it', 'my', 'your', 'our', 'the', 'this', 'that', 'team', 'everyone', 'everybody', 'someone', 'anyone', 'who', 'what', 'there', 'here', 'today', 'company']);

const kindOf = (q) => (/\bcomp(ensatory)?[ -]?offs?\b/.test(q) ? 'compoff'
    : /\bpermissions?\b/.test(q) ? 'permission'
        : /\b(attendance|regulari[sz]ations?|regulari[sz]e)\b/.test(q) ? 'attendance'
            : /\bleaves?\b/.test(q) ? 'leave' : 'request');

/** "what is priya working on" -> 'priya'. Returns '' when no name is there. */
export function personAsked(text) {
    const q = clean(text);
    const m = q.match(/\bwhat (?:is|are|'s) ([a-z][a-z.]+(?: [a-z][a-z.]+)?) (?:working on|doing|busy with|up to)\b/)
        || q.match(/\b([a-z][a-z.]+)'s (?:tasks?|workload|work ?load|assignments?|open tasks|work)\b/)
        || q.match(/\b(?:tasks?|workload|work) (?:of|for|assigned to) ([a-z][a-z.]+(?: [a-z][a-z.]+)?)\b/)
        || q.match(/\bwhat does ([a-z][a-z.]+) have\b/);
    if (!m) return '';
    const name = m[1].trim();
    return NOT_NAMES.has(name.split(' ')[0]) ? '' : name;
}

function teamIntentOf(q) {
    const asking = QUESTION.test(q);
    if (!asking && !MINE.test(q)) {
        const verb = q.match(/^(?:please |pls |kindly |can you |could you )?(approve|accept|grant|ok|okay|reject|deny|decline)\b/)
            || q.match(/\b(approve|reject|deny|decline)\b/);
        if (verb) return `${/^(approve|accept|grant|ok|okay)$/.test(verb[1]) ? 'approve' : 'reject'}_${kindOf(q)}`;
    }
    if (!/\b(leave|absent|late|present|pending|checked|approv)/.test(q)
        && /\bhow many (people|employees|staff|members|heads)\b|\bhead ?count\b|\b(total|number of) (employees|staff|people)\b/.test(q)) return 'org_headcount';
    if (/\b(pending|approvals?|waiting|awaiting)\b/.test(q)
        && /\b(org|organi[sz]ation|company)[ -]?wide\b|\bacross the (company|org|organi[sz]ation)\b|\b(whole|entire) (company|org|organi[sz]ation)\b|\bin the (company|org|organi[sz]ation)\b/.test(q)) return 'org_pending_summary';
    if (!MINE.test(q) && (/\b(waiting|awaiting|pending|needs?)\b.*\b(approval|review|sign[ -]?off)\b|\bapprovals?\b|\bto approve\b/.test(q)
        || /\b(pending|open|new) (leave |permission |comp[ -]?off |attendance )?(requests|applications)\b|\bpending (leaves|permissions|comp[ -]?offs?|regulari[sz]ations?)\b/.test(q))) return 'team_pending_approvals';
    if (/\b(overdue|delayed|behind schedule|past due|missed (a |the )?deadlines?)\b|\blate\b.*\btasks?\b|\btasks?\b.*\blate\b/.test(q)
        && /\b(team|everyone|anyone|anybody|across|people|who|company|org)\b/.test(q)) return 'team_overdue_tasks';
    if (personAsked(q)) return 'employee_task_load';
    // no team-wide workload answer yet: don't let it fall through to the user's own timer
    if (/\b(team|everyone|everybody)\b.*\b(working on|busy with|doing)\b/.test(q)) return 'others';
    if (!/\b(balance|pending|approv)/.test(q)
        && /\b(who|whos|anyone|anybody|which|list|show)\b.*\b(on leave|off (today|tomorrow|this week|next week)|on vacation|out of office|taking leave|on holiday)\b|\bteam\b.*\b(leaves?|time off|vacation)\b|\b(leave|vacation) (calendar|plan|schedule)\b/.test(q)) return 'team_on_leave';
    if (/\b(who|whos|anyone|anybody|which|list|show)\b.*\b(absent|late|not (yet )?(checked|logged|clocked)[ -]?in|hasn't checked|haven't checked|missing|present|in (the )?office|checked[ -]?in|came in|come in)\b|\b(team|everyone'?s?) (attendance|presence)\b|\bteam\b.*\b(absent|late|present|checked[ -]?in)\b/.test(q)) return 'team_attendance_today';
    if (/^(please |can you |could you )?(mark|move|set|change|update|put)\b.*\b(done|completed?|finished|in progress|in-progress|pending|open|to ?do)\b/.test(q)
        && !/\b(attendance|leave|present|absent|me)\b/.test(q)) return 'set_task_phase';
    return null;
}

/** caps (from roleCapabilities) is optional: without it, or for scope 'self', this is the L1 detector unchanged. */
export function detectIntent(text, caps) {
    const q = clean(text);
    if (!q || q.length > 160) return null;
    if (caps && caps.scope !== 'self') {
        const team = teamIntentOf(q);
        if (team) return { name: team, period: periodOf(q) };
    }
    if (OWN_LEAVE.test(q) && !ABOUT_OTHERS.test(q) && actionOf(q) === 'apply_leave') return { name: 'apply_leave', period: periodOf(q) };
    if (OTHERS.test(q) && DOMAIN.test(q)) return { name: 'others' };
    if (/^(hi|hii|hello|hey|good (morning|afternoon|evening))$/.test(q)) return { name: 'greet' };
    if (/^(help|menu)$|\bwhat can (you|u) do\b/.test(q)) return { name: 'help' };
    if (/\bwrap (up )?(my |the )?(day|work)\b|\bwrap up$|\b(end|close) my day\b|\bdone for (the day|today)\b/.test(q)) return { name: 'wrap_up' };
    if (/\bneeds? (my )?attention\b|\b(any|my) (alerts|warnings|reminders)\b|\banything pending( for me)?$/.test(q)) return { name: 'attention' };
    if (/\b(request|ask for|need|give me|assign me)\b.*\b(new|next|another) task\b/.test(q)) return { name: 'request_task' };
    if (/\b(need|ask for|request)\b.*\b(more time|extension)\b/.test(q)) return { name: 'more_time' };
    const action = actionOf(q);
    if (action) return { name: action, period: periodOf(q) };
    const found = QUESTIONS.find(([, pattern]) => pattern.test(q));
    return found ? { name: found[0], period: periodOf(q) } : null;
}
