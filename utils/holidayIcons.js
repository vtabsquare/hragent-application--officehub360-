// 18 plan P9.3 - holiday icons chosen by keyword, not hard-coded per festival.
// Order matters: the first matching rule wins. A holiday's crc6f_iconkey (set by an admin) overrides the match.
// Icons are Font Awesome (already loaded) or small inline SVGs; no image files.

const POT_SVG = `<svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true" focusable="false"><path fill="currentColor" d="M5 2h6v1.5H5zM3.5 5h9l-.6 1.2c1 .9 1.6 2.2 1.6 3.6 0 2.9-2.5 4.7-5.5 4.7S2.5 12.7 2.5 9.8c0-1.4.6-2.7 1.6-3.6zM6 3.5h4V5H6z"/><path fill="currentColor" opacity=".55" d="M12.8 1.2l.9.3-1.6 6.3-.9-.2z"/></svg>`;
const FLAG_SVG = `<svg viewBox="0 0 18 12" width="16" height="11" aria-hidden="true" focusable="false"><rect width="18" height="4" fill="#ff9933"/><rect y="4" width="18" height="4" fill="#fff"/><rect y="8" width="18" height="4" fill="#138808"/><circle cx="9" cy="6" r="1.5" fill="none" stroke="#000080" stroke-width=".5"/></svg>`;

const fa = (name) => ({ kind: "fa", value: name });
const svg = (markup) => ({ kind: "svg", value: markup });

export const HOLIDAY_ICON_KEYS = {
  diya: fa("fa-fire-flame-curved"),
  pot: svg(POT_SVG),
  tree: fa("fa-tree"),
  cheers: fa("fa-champagne-glasses"),
  flag: svg(FLAG_SVG),
  palette: fa("fa-palette"),
  moon: fa("fa-moon"),
  cross: fa("fa-cross"),
  dove: fa("fa-dove"),
  om: fa("fa-om"),
  worker: fa("fa-helmet-safety"),
  star: fa("fa-star"),
  calendar: fa("fa-calendar-day"),
  building: fa("fa-building"),
};

const RULES = [
  [/diwali|deepavali|deepawali/, "diya"],
  [/pongal|sankranti|sankranthi|lohri|bihu/, "pot"],
  [/christmas|xmas/, "tree"],
  [/new\s*year/, "cheers"],
  [/independence|republic/, "flag"],
  [/\bholi\b/, "palette"],
  [/\beid\b|ramzan|ramadan|bakrid|bakri|muharram|milad/, "moon"],
  [/good\s*friday|easter/, "cross"],
  [/gandhi/, "dove"],
  [/ganesh|vinayak|ganapati/, "om"],
  [/ayudha|vijaya|dussehra|dasara|navratri|durga|pooja|puja/, "om"],
  [/labou?r|may\s*day/, "worker"],
];

const TYPE_FALLBACK = { national: "flag", festival: "star", company: "building" };

/** The icon key for a holiday row (API shape) or a plain name. */
export function holidayIconKey(holiday) {
  const h = typeof holiday === "string" ? { crc6f_holidayname: holiday } : holiday || {};
  const manual = String(h.crc6f_iconkey || h.iconkey || "").trim().toLowerCase();
  if (manual && HOLIDAY_ICON_KEYS[manual]) return manual;
  const name = String(h.crc6f_holidayname || h.name || "").toLowerCase();
  for (const [re, key] of RULES) if (re.test(name)) return key;
  const type = String(h.crc6f_holidaytype || h.type || "").toLowerCase();
  return TYPE_FALLBACK[type] || "calendar";
}

/** Icon markup (14px). Decorative: the holiday name is always shown next to it. */
export function holidayIconHTML(holiday, className = "holiday-icon") {
  const icon = HOLIDAY_ICON_KEYS[holidayIconKey(holiday)];
  if (icon.kind === "svg") return `<span class="${className} holiday-icon-svg" aria-hidden="true">${icon.value}</span>`;
  return `<i class="fa-solid ${icon.value} ${className}" aria-hidden="true"></i>`;
}

/** Tint per icon group, used at 6-8 % opacity behind calendar cells. */
export function holidayTint(holiday) {
  const key = holidayIconKey(holiday);
  return (
    {
      diya: "#f59e0b",
      pot: "#d97706",
      tree: "#16a34a",
      cheers: "#8b5cf6",
      flag: "#f97316",
      palette: "#ec4899",
      moon: "#0ea5e9",
      cross: "#64748b",
      dove: "#0ea5e9",
      om: "#ea580c",
      worker: "#ca8a04",
      star: "#eab308",
      building: "#6366f1",
    }[key] || "#6366f1"
  );
}

export const HOLIDAY_ICON_CHOICES = [
  ["", "Automatic (from the name)"],
  ["diya", "Lamp (Diwali)"],
  ["pot", "Pot (Pongal)"],
  ["tree", "Tree (Christmas)"],
  ["cheers", "Glasses (New Year)"],
  ["flag", "Flag (national day)"],
  ["palette", "Colours (Holi)"],
  ["moon", "Moon (Eid)"],
  ["cross", "Cross (Good Friday)"],
  ["dove", "Dove"],
  ["om", "Om"],
  ["worker", "Helmet (Labour Day)"],
  ["star", "Star (festival)"],
  ["building", "Building (company)"],
  ["calendar", "Calendar"],
];
