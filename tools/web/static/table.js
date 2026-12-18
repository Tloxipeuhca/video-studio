"use strict";
// The list of videos as a table: a lesson with its Shorts folded under it, a filter and a sort on every
// column (text, number, date, list of values), and the video of the clicked line on the right with
// its preview, figures, comments and edit buttons. Filters and sorts only change what is shown: the
// figures come from the same data as the cards (app.js), which stay available.

const TBL_VIEW = "vs-view";
const tblView = () => { try { return localStorage.getItem(TBL_VIEW) === "cards" ? "cards" : "table"; } catch { return "table"; } };

const COLUMNS = [
  { id: "title", label: "Video", kind: "text", get: (r) => r.video.title },
  { id: "channel", label: "Channel", kind: "list", get: (r) => r.channels },
  { id: "state", label: "State", kind: "list", get: (r) => r.states },
  { id: "date", label: "Release", kind: "date", get: (r) => r.when },
  { id: "views", label: "Views", kind: "number", get: (r) => r.views, right: true },
  { id: "likes", label: "Likes", kind: "number", get: (r) => r.likes, right: true },
  { id: "comments", label: "Comm.", kind: "number", get: (r) => r.comments, right: true },
  { id: "subs", label: "Subscribers", kind: "number", get: (r) => r.subs, right: true },
];
const COL = Object.fromEntries(COLUMNS.map((c) => [c.id, c]));

const EMPTY_OPS = [["empty", "is empty"], ["notempty", "is not empty"]];
const OPS = {
  text: [["contains", "contains"], ["notcontains", "does not contain"], ["eq", "is equal to"], ["ne", "is different from"],
    ["starts", "starts with"], ["ends", "ends with"], ["regex", "regular expression"], ...EMPTY_OPS],
  number: [["gt", "greater than"], ["ge", "greater than or equal to"], ["lt", "less than"], ["le", "less than or equal to"],
    ["eq", "equal to"], ["ne", "different from"], ["between", "between (included)"], ...EMPTY_OPS],
  date: [["gt", "after"], ["lt", "before"], ["eq", "on"], ["between", "between"], ...EMPTY_OPS],
};
const needsValue = (op) => op !== "empty" && op !== "notempty";
const hasValue = (op, a, b) => !needsValue(op) || (op === "between" ? a !== "" && b !== "" : a !== "");
const opLabel = (kind, op) => (OPS[kind].find((o) => o[0] === op) || [0, op])[1];
const blank = (kind) => !OPS[kind] ? {} : ({ op: OPS[kind][0][0], a: "", b: "", join: "", op2: OPS[kind][0][0], a2: "", b2: "", cs: false });

// a regular expression typed by hand: an error is shown, never thrown
function regexOf(text, caseSensitive) {
  try { return { re: new RegExp(text, caseSensitive ? "" : "i") }; } catch (e) {
    return { err: e.message.replace(/^Invalid regular expression: (\/.*\/[a-z]*: )?/, "") };
  }
}

// one condition on one value; a condition without its value yet lets everything through
function testOne(kind, op, a, b, caseSensitive, value) {
  const none = value === null || value === undefined || value === "";
  if (op === "empty") return none;
  if (op === "notempty") return !none;
  if (!hasValue(op, a, b)) return true;
  if (none) return op === "ne" || op === "notcontains";
  if (kind === "text") {
    const x = caseSensitive ? String(value) : String(value).toLowerCase(), y = caseSensitive ? a : a.toLowerCase();
    switch (op) {
      case "contains": return x.includes(y);
      case "notcontains": return !x.includes(y);
      case "eq": return x === y;
      case "ne": return x !== y;
      case "starts": return x.startsWith(y);
      case "ends": return x.endsWith(y);
      case "regex": { const r = regexOf(a, caseSensitive); return r.err ? true : r.re.test(String(value)); }
      default: return true;
    }
  }
  const date = kind === "date";
  const x = date ? String(value).slice(0, 10) : Number(value), y = date ? a : Number(a), z = date ? b : Number(b);
  switch (op) {
    case "gt": return x > y;
    case "ge": return x >= y;
    case "lt": return x < y;
    case "le": return x <= y;
    case "eq": return x === y;
    case "ne": return x !== y;
    case "between": { const lo = y < z ? y : z, hi = y < z ? z : y; return x >= lo && x <= hi; }
    default: return true;
  }
}

const tbl = {
  sort: null, // { col, dir } chosen on a header; none: newest first
  cond: {}, // column -> condition(s)
  lists: {}, // column -> Set of the values kept (absent: all)
  menu: null, // column whose menu is open
  open: new Set(), // lessons unfolded
  sel: null, dismissed: false, tab: "preview", source: null,
};

// the sorts and filters of the columns are a convenience of this browser (not in the address: the list of a link stays whole)
const TBL_KEEP = "vs-columns";
function keepColumns() {
  try {
    localStorage.setItem(TBL_KEEP, JSON.stringify({ sort: tbl.sort, cond: tbl.cond, lists: Object.fromEntries(Object.entries(tbl.lists).map(([k, v]) => [k, [...v]])) }));
  } catch { /* private window */ }
}
try {
  const saved = JSON.parse(localStorage.getItem(TBL_KEEP));
  if (saved) { tbl.sort = saved.sort || null; tbl.cond = saved.cond || {}; tbl.lists = Object.fromEntries(Object.entries(saved.lists || {}).map(([k, v]) => [k, new Set(v)])); }
} catch { /* nothing kept */ }

const condOf = (col) => ({ ...blank(COL[col].kind), ...(tbl.cond[col] || {}) });
function setCond(col, patch) { tbl.cond[col] = { ...condOf(col), ...patch }; }

function colActive(col) {
  const c = COL[col];
  if (c.kind === "list") return tbl.lists[col] !== undefined;
  const v = condOf(col);
  return hasValue(v.op, v.a, v.b) || (!!v.join && hasValue(v.op2, v.a2, v.b2));
}
const anyActive = () => COLUMNS.some((c) => colActive(c.id));

function rowPasses(r) {
  for (const c of COLUMNS) {
    if (!colActive(c.id)) continue;
    const value = c.get(r);
    if (c.kind === "list") {
      if (!(value.length ? value.some((x) => tbl.lists[c.id].has(x)) : tbl.lists[c.id].has(""))) return false;
      continue;
    }
    const v = condOf(c.id), cs = v.cs;
    const first = testOne(c.kind, v.op, v.a, v.b, cs, value);
    const ok = !v.join ? first : (v.join === "and"
      ? first && testOne(c.kind, v.op2, v.a2, v.b2, cs, value)
      : first || testOne(c.kind, v.op2, v.a2, v.b2, cs, value));
    if (!ok) return false;
  }
  return true;
}

function describe(col) {
  const c = COL[col];
  if (c.kind === "list") {
    const kept = [...tbl.lists[col]].map((x) => (x ? translate(x) : translate("(none)")));
    return `${translate(c.label)} : ${kept.length ? kept.join(", ") : translate("none")}`;
  }
  const v = condOf(col);
  const one = (op, a, b) => !hasValue(op, a, b) ? null
    : `${translate(opLabel(c.kind, op))}${!needsValue(op) ? "" : op === "between" ? ` « ${a} » ${translate("and")} « ${b} »` : ` « ${a} »`}`;
  const parts = [one(v.op, v.a, v.b), v.join ? one(v.op2, v.a2, v.b2) : null].filter(Boolean);
  return `${translate(c.label)} ${parts.join(v.join === "or" ? ` ${translate("OR")} ` : ` ${translate("AND")} `)}`;
}
function resetColumn(col) { delete tbl.cond[col]; delete tbl.lists[col]; }

// ------------------------------------------------------------------ the rows
// the channel of a video as the page names it: the YouTube channel, else the platform
const tblChan = (p) => (p.platform === "youtube" ? p.account || "YouTube" : NAMES[p.platform]);
const primaryRow = (rows) => rows.find((p) => p.platform === "youtube") || rows[0];

function toRow(item) {
  const { video, rows } = item, main = primaryRow(rows) || {};
  const shown = rows.filter((p) => p.platform === "youtube");
  return {
    item, video, rows, main, when: main.at || null, // the day it went out, or will go out: none for a private video without a release time
    key: video.folder || video.youtube_id || video.title,
    channels: [...new Set((shown.length ? shown : rows).map(tblChan))], states: main.label ? [main.label] : [],
    tiktok: rows.some((p) => p.platform === "tiktok" && p.id),
    views: total(rows, (p) => p.views), likes: total(rows, (p) => p.likes), comments: total(rows, (p) => p.comments),
    subs: total(rows, (p) => (p.platform === "youtube" && watch?.available ? watch.videos[p.id]?.subscribersGained : undefined)), // subscribers won by the video (YouTube Analytics)
    pending: total(rows, (p) => p.pending) || 0,
  };
}

const DEFAULT_SORT = { col: "date", dir: "desc" };
function sortRows(rows) {
  const sort = tbl.sort || DEFAULT_SORT;
  const c = COL[sort.col], f = sort.dir === "asc" ? 1 : -1;
  const key = (r) => { const v = c.get(r); return c.kind === "list" ? (v[0] || "") : c.id === "title" ? v.toLowerCase() : v; };
  return [...rows].sort((a, b) => {
    const x = key(a), y = key(b);
    if (x === null || x === undefined) return (y === null || y === undefined) ? 0 : 1;
    if (y === null || y === undefined) return -1;
    return x < y ? -f : x > y ? f : 0;
  });
}

// [{ row, kids: [row], group }] in display order. A lesson shows when it or one of its Shorts passes the
// filters; a Short whose lesson is not in the list stays alone.
function arrange(items) {
  const all = sortRows(items.map(toRow));
  const lessons = new Map(all.filter((r) => r.video.format !== "short")
    .flatMap((r) => [[r.video.youtube_id, r], [r.video.folder, r]].filter(([k]) => k)));
  const lessonOf = (r) => (r.video.format === "short" ? lessons.get(r.video.related_to) || lessons.get(r.video.links?.[0]) : undefined);
  const kidsOf = new Map();
  for (const r of all) {
    const lesson = lessonOf(r);
    if (lesson && rowPasses(r)) kidsOf.set(lesson, [...(kidsOf.get(lesson) || []), r]);
  }
  const out = [];
  for (const r of all) {
    if (lessonOf(r)) continue;
    const kids = kidsOf.get(r) || [];
    const hasKids = r.video.format !== "short" && all.some((k) => lessonOf(k) === r);
    if (rowPasses(r) || kids.length) out.push({ row: r, kids, group: hasKids, own: rowPasses(r), allKids: all.filter((k) => lessonOf(k) === r) });
  }
  return out;
}

// ------------------------------------------------------------------ drawing
const tblNum = (n) => (n === null || n === undefined ? "—" : num(n));
const cumul = (rows, key) => rows.reduce((t, r) => t + (r[key] || 0), 0);
const STATE_COLOR = { public: "#4ade80", scheduled: "#fbbf24", planned: "#fbbf24" };
// "15 déc. 17:00", with the year only when it is not this year
const shortDate = (iso) => {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  const opts = { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" };
  if (d.getFullYear() !== new Date().getFullYear()) opts.year = "numeric";
  return d.toLocaleString(LOCALE, opts);
};

function tableRow(r, { kid, group, kids, own, allKids }) {
  const key = r.key, opened = tbl.open.has(key), lines = [];
  const chevron = group ? el("button", { type: "button", class: "chev", "aria-expanded": String(opened), "aria-label": opened ? "Fold the Shorts" : "Unfold the Shorts",
    onclick: (e) => { e.stopPropagation(); if (opened) tbl.open.delete(key); else tbl.open.add(key); redrawTable(); } }, opened ? "▾" : "▸") : null;
  const kind = r.video.format === "short" ? "Short" : "Lesson";
  // the Shorts of a lesson: online, scheduled (a release time is set), and the rest (private, draft, not sent)
  const count = (test) => (group ? allKids.filter((k) => test(k.main.state)).length : 0);
  const live = count((x) => x === "public"), planned = count((x) => x === "scheduled" || x === "planned");
  const other = group ? allKids.length - live - planned : 0;
  // what is left to do on a lesson stands out: coloured counts of its Shorts (online, scheduled, private or draft)
  const WORDS = LANG === "fr"
    ? { online: (n) => `${n} ${n > 1 ? "Shorts en ligne" : "Short en ligne"}`, planned: (n) => `${n} ${n > 1 ? "programmés" : "programmé"}`, other: (n) => `${n} ${n > 1 ? "privés ou brouillons" : "privé ou brouillon"}` }
    : { online: (n) => `${n} ${n > 1 ? "Shorts" : "Short"} online`, planned: (n) => `${n} scheduled`, other: (n) => `${n} private or draft` };
  const chip = (cls, text) => el("span", { class: `kc ${cls}` }, text);
  const counts = group ? [chip("on", WORDS.online(live)), planned ? chip("wait", WORDS.planned(planned)) : null, other ? chip("off", WORDS.other(other)) : null] : [];
  const meta = [translate(kind), ...counts];
  const showCumul = group && !opened && allKids.length;
  const more = (name) => (showCumul ? cumul(allKids, name) : 0); // the Shorts of a lesson folded under it
  const figure = (name) => [el("span", { class: name === "views" ? "strong" : "" }, tblNum(r[name])),
    more(name) ? el("span", { class: "cum", title: translate("Total of the Shorts of this lesson") }, `+${num(more(name))}${name === "views" ? ` ${translate("Shorts")}` : ""}`) : null];
  const state = r.main.state || "";
  const tr = el("tr", { class: `${kid ? "kid" : group || r.video.format !== "short" ? "lesson" : ""}${tbl.sel === key ? " sel" : ""}${own === false ? " dim" : ""}`.trim(), tabindex: "0",
    "aria-selected": String(tbl.sel === key), onclick: () => selectRow(r), onkeydown: (e) => { if (e.key === "Enter") selectRow(r); } },
    el("td", {}, el("div", { class: "tcell" }, chevron,
      el("span", { class: "tcol" }, el("span", { class: r.video.format === "short" ? "ttl" : "ttl bold" }, r.video.title),
        el("span", { class: "meta" }, meta.map((m, i) => (i ? [" ", m] : m)), r.tiktok ? [" · ", el("span", { class: "tt" }, "TikTok")] : null, r.pending ? el("span", { class: "count" }, `${r.pending}`) : null)))),
    el("td", {}, el("span", { class: "chan" }, r.channels.join(", "))),
    el("td", {}, el("span", { style: `color:${STATE_COLOR[state] || "#a8a29e"}` }, r.states[0] || "—")),
    el("td", {}, r.when ? shortDate(r.when) : el("span", { class: "muted" }, translate("Not scheduled yet"))),
    ...["views", "likes", "comments", "subs"].map((name) => el("td", { class: (r[name] === null || r[name] === undefined) && !more(name) ? "nil" : "" }, figure(name))), // "nil": no figure, left out of the phone list
    el("td", {}, el("button", { type: "button", class: "go", "aria-label": translate("See the details"), onclick: (e) => { e.stopPropagation(); selectRow(r); } }, "›")));
  lines.push(tr);
  if (group && opened) for (const k of kids) lines.push(...tableRow(k, { kid: true, kids: [], group: false, allKids: [] }));
  return lines;
}

let tblItems = [];
function drawBody() {
  const groups = arrange(tblItems);
  const body = $("tbl-body");
  body.replaceChildren(...groups.flatMap((g) => tableRow(g.row, g)));
  if (!groups.length) body.append(el("tr", {}, el("td", { colspan: COLUMNS.length + 1, class: "muted" }, tblItems.length ? "No video matches these filters." : "No video yet.")));
  const lessons = groups.length, shorts = groups.reduce((n, g) => n + (g.group ? g.allKids.length : g.row.video.format === "short" ? 1 : 0), 0);
  $("tbl-count").textContent = translate(`${lessons} lessons or videos · ${shorts} Shorts`);
  const gone = $("tbl-deleted"); // the videos deleted on YouTube: a button only when there are some
  gone.hidden = !deletedCount();
  gone.setAttribute("aria-pressed", String(showDeleted));
  gone.textContent = `${translate(showDeleted ? "Hide the deleted" : "Show the deleted")} (${deletedCount()})`;
  $("tbl-clear").hidden = !anyActive();
  drawChips();
  for (const c of COLUMNS) {
    const mark = $(`th-${c.id}`);
    if (!mark) continue;
    const sort = tbl.sort || DEFAULT_SORT, sorted = sort.col === c.id, active = colActive(c.id);
    mark.textContent = `${active ? "⛃ " : ""}${sorted ? (sort.dir === "asc" ? "▲" : "▼") : "▾"}`;
    mark.parentElement.classList.toggle("on", active || sorted);
  }
}

function drawChips() {
  $("tbl-chips").replaceChildren(...COLUMNS.filter((c) => colActive(c.id)).map((c) => el("button", { type: "button", class: "chip",
    "aria-label": `${translate("Remove the filter")} ${describe(c.id)}`, onclick: () => { resetColumn(c.id); closeMenu(); redrawTable(); } }, `${describe(c.id)} ✕`)));
}

function redrawTable() { keepColumns(); if ($("tbl-body")) { drawBody(); drawPanel(); } }
const WIDTHS = { title: "22%", channel: "12%", state: "11%", date: "12%", views: "12%", likes: "8%", comments: "8%", subs: "9%" };

function renderTable(items) {
  tblItems = items;
  if ($("tbl-body")) { drawBody(); drawPanel(); return; } // the layout stays: a video being played is not interrupted
  if (tbl.sel === null && !tbl.dismissed && items.length) tbl.sel = toRow(sortRows(items.map(toRow))[0].item).key; // as in the model: one video is already open
  const head = el("tr", {}, COLUMNS.map((c) => el("th", { scope: "col", style: `width:${WIDTHS[c.id]}`, "aria-sort": (tbl.sort || DEFAULT_SORT).col === c.id ? ((tbl.sort || DEFAULT_SORT).dir === "asc" ? "ascending" : "descending") : "none" },
    el("button", { type: "button", class: "colbtn", "aria-haspopup": "dialog", onclick: (e) => toggleMenu(c.id, e.currentTarget.closest("th")) },
      translate(c.label), el("span", { id: `th-${c.id}`, class: "mark", "aria-hidden": "true" }, "▾")))), el("th", { scope: "col", style: "width:6%" }, el("span", { class: "sr" }, "Actions")));
  const table = el("table", { class: "t" },
    el("colgroup", {}, COLUMNS.map((c) => el("col", { style: `width:${WIDTHS[c.id]}` })), el("col", { style: "width:6%" })), el("thead", {}, head), el("tbody", { id: "tbl-body" }));
  $("list").replaceChildren(el("div", { class: "tbl-layout" },
    el("div", { class: "tbl-main" },
      el("div", { class: "tbl-top" }, el("span", { id: "tbl-count", class: "cnt", role: "status" }),
        el("button", { type: "button", id: "tbl-clear", class: "pill", hidden: true, onclick: () => { tbl.cond = {}; tbl.lists = {}; closeMenu(); redrawTable(); } }, "Clear the filters"),
        el("span", { id: "tbl-chips", class: "chips" }),
        el("span", { class: "grow" }),
        el("button", { type: "button", id: "tbl-deleted", class: "tbtn", hidden: true, onclick: () => setShowDeleted(!showDeleted) }),
        el("button", { type: "button", class: "tbtn", onclick: () => { tbl.open = new Set(tblItems.map((i) => toRow(i).key)); redrawTable(); } }, "Unfold all"),
        el("button", { type: "button", class: "tbtn", onclick: () => { tbl.open.clear(); redrawTable(); } }, "Fold all"),
        el("button", { type: "button", class: "tbtn", onclick: () => setView("cards") }, "Cards")),
      el("div", { class: "tbl-wrap", id: "tbl-wrap" }, el("div", { id: "tbl-menu", class: "colmenu", hidden: true, role: "dialog" }), table)),
    el("aside", { id: "vpanel", class: "vpanel", "aria-label": translate("Selected video") })));
  drawBody();
  drawPanel();
}

function selectRow(r) {
  tbl.sel = r.key;
  tbl.source = null;
  try {
    const url = new URL(window.location.href);
    if (tabOfPath(url.pathname) === "videos" || !tabOfPath(url.pathname)) { url.searchParams.set("video", r.key); window.history.replaceState(null, "", url); }
  } catch { /* the address is a convenience */ }
  drawBody();
  drawPanel();
  // on a phone the panel sits under the list: bring it into view
  if (window.matchMedia("(max-width:900px)").matches && $("vpanel") && !$("vpanel").hidden) $("vpanel").scrollIntoView({ behavior: "smooth", block: "start" });
}

// a click on the tile of a channel keeps only its videos (a second click shows all again)
function tableFilterChannel(platform, account) {
  const label = platform === "youtube" ? account : NAMES[platform];
  const only = tbl.lists.channel && tbl.lists.channel.size === 1 && tbl.lists.channel.has(label);
  if (only) delete tbl.lists.channel; else tbl.lists.channel = new Set([label]);
  redrawTable();
}

// ------------------------------------------------------------------ the menu of a column
function closeMenu() { tbl.menu = null; const m = $("tbl-menu"); if (m) m.hidden = true; }
function toggleMenu(col, th) {
  if (tbl.menu === col) return closeMenu();
  tbl.menu = col;
  buildMenu(col, th);
}

function menuInput(type, value, onInput, label, placeholder) {
  return el("input", { type, value, placeholder, "aria-label": label, oninput: (e) => onInput(e.target.value) });
}

function conditionBlock(col, n) {
  const c = COL[col], kind = c.kind, v = condOf(col), sfx = n === 2 ? "2" : "";
  const op = v["op" + sfx], a = v["a" + sfx], b = v["b" + sfx];
  const block = el("div", { class: "cond" });
  if (n === 2) {
    block.append(el("div", { class: "joiner" },
      ...["and", "or"].map((j) => el("button", { type: "button", "aria-pressed": String(v.join === j), class: v.join === j ? "on" : "",
        onclick: () => { setCond(col, { join: j }); rebuild(col); redrawTable(); } }, j === "and" ? "AND" : "OR")),
      el("span", { class: "grow" }),
      el("button", { type: "button", class: "plain", onclick: () => { setCond(col, { join: "", a2: "", b2: "" }); rebuild(col); redrawTable(); } }, "Remove")));
  }
  const select = el("select", { "aria-label": translate("Operator"), onchange: (e) => { setCond(col, { ["op" + sfx]: e.target.value }); rebuild(col); redrawTable(); } },
    OPS[kind].map(([value, label]) => el("option", { value, selected: value === op ? true : null }, label)));
  block.append(el("label", { class: "muted" }, n === 2 ? "Second condition" : "Condition"), select);
  const type = kind === "number" ? "number" : kind === "date" ? "date" : "text";
  const placeholder = kind === "text" ? (op === "regex" ? "e.g. ^(The|A) .* area$" : "e.g. triangle") : "";
  const onInput = (key) => (value) => { setCond(col, { [key + sfx]: value }); drawBody(); const note = block.querySelector(".rxnote"); if (note) note.replaceWith(regexNote(op, value)); updateColumnMark(col); };
  if (needsValue(op)) block.append(menuInput(type, a, onInput("a"), translate("Value"), placeholder));
  if (op === "between") block.append(menuInput(type, b, onInput("b"), translate("Second value"), translate("and…")));
  if (op === "regex") block.append(regexNote(op, a));
  return block;
}
function updateColumnMark(col) { redrawTable(); }
function regexNote(op, text) {
  const note = el("div", { class: "rxnote" });
  if (op === "regex" && text !== "") {
    const r = regexOf(text, condOf(tbl.menu).cs);
    note.className = `rxnote ${r.err ? "bad" : "ok"}`;
    note.textContent = translate(r.err ? `Invalid expression (ignored): ${r.err}` : "Valid expression");
  }
  return note;
}

function rebuild(col) { const th = $(`th-${col}`)?.closest("th"); if (th) buildMenu(col, th); }

function buildMenu(col, th) {
  const c = COL[col], menu = $("tbl-menu"), v = condOf(col);
  const sortButton = (dir, label) => el("button", { type: "button", class: tbl.sort?.col === col && tbl.sort.dir === dir ? "pick on" : "pick",
    onclick: () => { tbl.sort = { col, dir }; redrawTable(); } }, label);
  const asc = c.kind === "number" ? "Smallest first" : c.kind === "date" ? "Oldest first" : "A → Z";
  const desc = c.kind === "number" ? "Largest first" : c.kind === "date" ? "Newest first" : "Z → A";
  const parts = [el("strong", {}, translate(c.label)), sortButton("asc", translate(asc)), sortButton("desc", translate(desc))];
  if (c.kind === "list") {
    const values = [...new Set(tblItems.flatMap((i) => c.get(toRow(i))))].sort();
    const all = values.length === 0 ? [] : values;
    const kept = tbl.lists[col];
    const search = el("input", { type: "search", "aria-label": translate("Search a value"), placeholder: translate("Search a value"),
      oninput: (e) => { const q = e.target.value.toLowerCase(); for (const l of list.children) l.hidden = !l.textContent.toLowerCase().includes(q); } });
    const list = el("div", { class: "values" }, all.map((value) => el("label", {},
      el("input", { type: "checkbox", checked: !kept || kept.has(value) ? true : null,
        onchange: (e) => {
          const set = tbl.lists[col] || new Set(all);
          if (e.target.checked) set.add(value); else set.delete(value);
          if (all.every((x) => set.has(x))) delete tbl.lists[col]; else tbl.lists[col] = set;
          redrawTable();
        } }), ` ${translate(value)}`)));
    const setAll = (on) => () => { if (on) delete tbl.lists[col]; else tbl.lists[col] = new Set(); rebuild(col); redrawTable(); };
    parts.push(el("div", { class: "valbar" }, el("button", { type: "button", onclick: setAll(true) }, "Select all"), el("button", { type: "button", onclick: setAll(false) }, "None")), search, list);
  } else {
    parts.push(conditionBlock(col, 1));
    if (v.join) parts.push(conditionBlock(col, 2));
    else parts.push(el("button", { type: "button", class: "plain add", onclick: () => { setCond(col, { join: "and" }); rebuild(col); } }, "+ Add a condition"));
    if (c.kind === "text") parts.push(el("label", { class: "check" }, el("input", { type: "checkbox", checked: v.cs ? true : null,
      onchange: (e) => { setCond(col, { cs: e.target.checked }); rebuild(col); redrawTable(); } }), " ", "Match the case"));
  }
  parts.push(el("div", { class: "menuend" }, el("button", { type: "button", onclick: () => { resetColumn(col); if (tbl.sort?.col === col) tbl.sort = null; rebuild(col); redrawTable(); } }, "Clear"),
    el("button", { type: "button", class: "primary", onclick: closeMenu }, "OK")));
  menu.replaceChildren(...parts);
  menu.hidden = false;
  const wrap = $("tbl-wrap").getBoundingClientRect(), box = th.getBoundingClientRect();
  const width = Math.min(300, wrap.width);
  menu.style.width = `${width}px`;
  menu.style.top = `${box.bottom - wrap.top + 4}px`;
  menu.style.left = `${Math.max(0, Math.min(box.left - wrap.left, wrap.width - width))}px`;
}
document.addEventListener("pointerdown", (e) => {
  if (!tbl.menu) return;
  if (e.target.closest("#tbl-menu") || e.target.closest(".colbtn")) return;
  closeMenu();
});
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && tbl.menu) closeMenu(); });

// ------------------------------------------------------------------ the panel of the selected video
function selectedVideo() {
  if (!data || !tbl.sel) return null;
  return data.videos.find((v) => (v.folder || v.youtube_id || v.title) === tbl.sel) || null;
}

let panelKey = null;
function drawPanel() {
  const box = $("vpanel");
  if (!box) return;
  const video = selectedVideo();
  box.hidden = !video;
  const key = video ? [tbl.sel, tbl.tab, tbl.source, video.platforms.map((p) => p.state).join(",") + (tbl.tab === "preview" ? "" : video.platforms.map((p) => [p.views, p.likes, p.comments, p.pending, p.delta24, p.state]).join("|"))].join("#") : "none";
  if (key === panelKey && box.childNodes.length) return; // same content: the player keeps playing
  panelKey = key;
  if (!video) { box.replaceChildren(); return; }
  const rows = video.platforms, main = primaryRow(rows) || {};
  const comments = rows.reduce((n, p) => n + (p.comments || 0), 0);
  const tab = (id, label) => el("button", { type: "button", role: "tab", class: tbl.tab === id ? "on" : "", "aria-selected": String(tbl.tab === id),
    onclick: () => { tbl.tab = id; drawPanel(); } }, label);
  const body = { preview: panelPreview, stats: panelStats, comments: panelComments, edit: panelEdit }[tbl.tab](video, rows);
  box.replaceChildren(
    el("div", { class: "phead" }, el("strong", {}, video.title),
      el("button", { type: "button", class: "x", "aria-label": translate("Close"), onclick: () => { tbl.sel = null; tbl.dismissed = true; panelKey = null; drawBody(); drawPanel(); } }, "×")),
    el("div", { class: "ptabs", role: "tablist", "aria-label": translate("Section") },
      tab("preview", "Overview"), tab("stats", "Stats"), tab("comments", `${translate("Comm.")} ${comments}`), tab("edit", "Edit")),
    ...[].concat(body).filter(Boolean));
}

function panelPreview(video, rows) {
  const available = sources(video);
  const source = available.find((s) => s.name === tbl.source) || available[0];
  const long = video.format !== "short";
  const known = source?.row?.ratio || rows.map((p) => p.ratio).find(Boolean) || (long ? 16 / 9 : 9 / 16);
  let element = null;
  if (source?.name === "file") {
    element = el("video", { class: "player", controls: true, playsinline: true, src: source.url,
      poster: video.files.thumbnail ? mediaUrl(video.folder, "thumbnail") : null, onerror: () => toast("The browser cannot play this file.", true) });
  } else if (source) {
    element = el("iframe", { class: "player", title: `${source.label}: ${video.title}`, allow: ALLOW, allowfullscreen: true, scrolling: "no",
      referrerpolicy: "strict-origin-when-cross-origin", src: source.url.replace("autoplay=1", "autoplay=0") });
  }
  const stage = el("div", { class: "pstage", style: `width:${long ? "100%" : "46%"};aspect-ratio:${known}` }, element,
    element ? el("button", { type: "button", class: "full", "aria-label": translate("Preview full screen"),
      onclick: () => (stage.requestFullscreen ? stage.requestFullscreen() : showPlayer(video, source?.name)) }, `${translate("Full screen")} ⤢`) : el("span", {}, translate("Nothing to play")));
  const main = primaryRow(rows) || {};
  const tiktok = rows.find((p) => p.platform === "tiktok" && safeUrl(p.url));
  const youtube = rows.find((p) => p.platform === "youtube" && safeUrl(p.url));
  const meta = [translate(long ? "Lesson" : "Short"), tblChan(main), main.label, video.platforms.length && primaryRow(rows)?.at ? shortDate(primaryRow(rows).at) : translate("Not scheduled yet")].filter(Boolean).join(" · ");
  return [
    available.length > 1 ? el("div", { class: "psrc" }, available.map((s) => el("button", { type: "button", class: s === source ? "on" : "", onclick: () => { tbl.source = s.name; drawPanel(); } }, s.name === "file" ? "Server file" : s.label))) : null,
    stage,
    el("div", { class: "pmeta" }, meta),
    el("div", { class: "pbtns" },
      video.folder ? el("button", { type: "button", class: "pbtn", onclick: (e) => guard(e.currentTarget, () => showInfo(video.folder)) }, "Video info") : null,
      youtube ? el("a", { class: "pbtn", href: youtube.url, target: "_blank", rel: "noopener" }, "Open on YouTube") : null,
      tiktok ? el("a", { class: "pbtn tt", href: tiktok.url, target: "_blank", rel: "noopener" }, "Open on TikTok") : null, // TikTok only when the video is on TikTok
      removedButtons(video, rows, "pbtn")),
  ];
}

function panelStats(video, rows) {
  const main = rows.find((p) => p.platform === "youtube" && p.id) || rows.find((p) => p.id) || primaryRow(rows) || {};
  const w = main.platform === "youtube" && watch?.available ? watch.videos[main.id] : null;
  const tile = (label, value) => el("div", { class: "stile" }, el("div", { class: "muted" }, label), el("strong", {}, value));
  const trend = main.trend && main.trend.length > 1 ? main.trend : null;
  const peak = trend ? Math.max(...trend.map((v, i) => (i ? v - trend[i - 1] : 0)), 1) : 1;
  const days = trend ? trend.slice(-12).map((v, i, all) => Math.max(0, i ? v - all[i - 1] : 0)) : [];
  return [
    el("div", { class: "stiles" }, tile("Views", tblNum(main.views)), tile("Likes", tblNum(main.likes)), tile("Subscribers gained", tblNum(w ? w.subscribersGained : null)),
      tile("Watched on average", w ? percent(w.averageViewPercentage / 100) : "—"), tile("Still there at the end", w && w.endRatio !== null && w.endRatio !== undefined ? percent(w.endRatio) : "—")),
    el("div", { class: "muted" }, trend ? "Views per day since release" : main.views === undefined ? "Scheduled: no figures yet." : "The curve needs a few days of figures."),
    el("div", { class: "pbars", "aria-hidden": "true" }, (days.length ? days : new Array(12).fill(0)).map((n) => el("span", { style: `height:${Math.max(2, Math.round((n / peak) * 100))}%` }))),
    main.id ? el("button", { type: "button", class: "pbtn", onclick: () => showPerformance(video, main) }, "Open the statistics page") : null,
  ];
}

function panelComments(video, rows) {
  const yt = rows.find((p) => p.platform === "youtube" && p.id);
  const tt = rows.find((p) => p.platform === "tiktok" && p.id);
  if (!yt) {
    return [tt ? el("div", { class: "muted" }, `${num(tt.comments)} comment(s). TikTok's public API gives their number only: they cannot be listed or answered from here.`)
      : el("div", { class: "muted" }, "No comment on this video."),
      tt && safeUrl(tt.url) ? el("a", { class: "pbtn tt", href: tt.url, target: "_blank", rel: "noopener" }, "Open on TikTok") : null];
  }
  const box = el("div", { class: "pcomments" }, el("p", { class: "muted" }, "Loading…"));
  openComments = { videoId: yt.id, account: yt.account ?? owner.get(`youtube:${yt.id}`), into: box };
  reloadComments().catch((e) => box.replaceChildren(el("div", { class: "warn" }, e.message)));
  return [box, safeUrl(yt.url) ? el("a", { class: "pbtn", href: yt.url, target: "_blank", rel: "noopener" }, "Open on YouTube") : null];
}

// the same form as "Edit" on a card, in the panel
function panelEdit(video, rows) {
  const yt = rows.find((p) => p.platform === "youtube" && p.id);
  if (!yt) {
    return [el("div", { class: "muted" }, "Only YouTube videos are edited here."),
      video.folder ? el("button", { type: "button", class: "pbtn", onclick: (e) => guard(e.currentTarget, () => showInfo(video.folder)) }, "Video info") : null];
  }
  const box = el("div", { class: "pedit" }, el("p", { class: "muted" }, "Loading…"));
  const scope = scopeFor("youtube", yt.id);
  api(`/api/youtube/videos/${encodeURIComponent(yt.id)}`, undefined, scope).then((v) => {
    const title = el("input", { type: "text", maxlength: 100, value: v.title });
    const description = el("textarea", { rows: 6, maxlength: 5000 });
    description.value = v.description;
    const privacy = select(VISIBILITY, v.privacy);
    const save = el("button", { type: "submit", class: "pbtn primary" }, "Save");
    const fld = (label, control, hint) => el("label", { class: "pfield" }, el("span", { class: "muted" }, label), control, hint ? el("span", { class: "muted small" }, hint) : null);
    const form = el("form", {}, fld("Title", title), fld("Description and hashtags", description),
      fld("Visibility", privacy, v.publish_at ? `Scheduled release on ${when(v.publish_at)}: changing the visibility cancels it.` : null),
      el("div", { class: "pbtns" }, save, el("button", { type: "button", class: "pbtn", onclick: () => { panelKey = null; drawPanel(); } }, "Cancel")),
      el("div", { class: "muted small" }, "Subtitles, thumbnail and TikTok text are also set in the video info."),
      video.folder ? el("button", { type: "button", class: "pbtn", onclick: (e) => guard(e.currentTarget, () => showInfo(video.folder)) }, "Video info") : null);
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      if (privacy.value !== v.privacy && !window.confirm(translate(`Change the visibility from "${v.privacy}" to "${privacy.value}" on YouTube?`))) return;
      guard(save, async () => {
        const changes = {};
        if (title.value !== v.title) changes.title = title.value;
        if (description.value !== v.description) changes.description = description.value;
        if (privacy.value !== v.privacy) changes.privacy = privacy.value;
        await api(`/api/youtube/videos/${encodeURIComponent(yt.id)}`, changes, scope);
        toast("Saved on YouTube.");
        panelKey = null;
        await load("cached");
      });
    });
    box.replaceChildren(form);
  }).catch((e) => box.replaceChildren(el("div", { class: "warn" }, e.message)));
  return [box];
}

// ------------------------------------------------------------------ the choice between table and cards
function setView(view) {
  try { localStorage.setItem(TBL_VIEW, view); } catch { /* private window */ }
  applyView();
  renderList();
}
function applyView() {
  const view = tblView();
  for (const b of $("f-views").children) { b.classList.toggle("on", b.dataset.view === view); b.setAttribute("aria-pressed", String(b.dataset.view === view)); }
  document.body.classList.toggle("as-table", view === "table");
}
for (const b of $("f-views").children) b.addEventListener("click", () => setView(b.dataset.view));
applyView();
{ // the address of a shared link: ?video=<folder>
  const wanted = new URLSearchParams(window.location.search).get("video");
  if (wanted) tbl.sel = wanted;
}
