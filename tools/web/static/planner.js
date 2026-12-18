"use strict";
// "Planning" tab: every publication of the channels ticked, on a timeline or on a board, moved and
// edited there. It draws `data` (app.js). Nothing is written before "Apply": changes wait in `plan.pending`.
//   - a video already on YouTube is changed on YouTube (title, description, tags, visibility, release time);
//   - a video not sent yet is changed in its publish.json on the server ("schedule" for the time);
//   - TikTok gives no way to change what it already has.

const HOUR = 36e5, DAY = 864e5;
const PL_SPANS = [["1 d", 1], ["2 d", 2], ["1 wk", 7], ["2 wk", 14], ["1 mo", 31]];
const PL_STATES = {
  none: "Not scheduled", planned: "Planned (server uploads)", scheduled: "Scheduled on YouTube",
  hand: "To finish by hand", published: "Published", problem: "Problem",
};
const PL_PRIVACY = [["public", "Public"], ["unlisted", "Unlisted (link only)"], ["private", "Private"]];
// shape as well as colour: online and scheduled must never be mistaken for each other
const PL_MARKS = { scheduled: "◷", published: "✓", planned: "⇪", hand: "✋", problem: "✕", none: "" };
const PL_LABELS = { at: "time", title: "title", description: "description", tags: "tags", privacy: "visibility", caption: "caption", hashtags: "hashtags" };

const plan = {
  view: "tl", span: 14, start: null, folded: [], published: true, slots: true, week: 0,
  sel: new Set(), current: null, pending: new Map(), details: new Map(), entries: new Map(), failed: new Map(),
};

const plStore = (key, value) => {
  try {
    if (value === undefined) return JSON.parse(localStorage.getItem(key));
    localStorage.setItem(key, JSON.stringify(value));
  } catch { /* private window: the choice is not kept */ }
  return null;
};

const startOfDay = (t) => new Date(t).setHours(0, 0, 0, 0);
const hm = (t) => new Date(t).toLocaleTimeString(LOCALE, { hour: "2-digit", minute: "2-digit" });
const dayName = (t) => new Date(t).toLocaleDateString(LOCALE, { weekday: "short", day: "numeric" });
const moment = (t) => new Date(t).toLocaleString(LOCALE, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const pad = (n) => String(n).padStart(2, "0");
const localInput = (t) => {
  const d = new Date(t);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
};
// with the offset of this browser: the server may live in another time zone
const isoLocal = (t) => {
  const offset = -new Date(t).getTimezoneOffset(), size = Math.abs(offset);
  return `${localInput(t)}:00${offset < 0 ? "-" : "+"}${pad(Math.floor(size / 60))}:${pad(size % 60)}`;
};

// ------------------------------------------------------------------------ data
const canWrite = (platform, account) =>
  accountInfo?.[platform]?.accounts.find((a) => a.name === account)?.write !== false;

// uploaded a few minutes ago with a release time: YouTube has not listed it in the last reading yet
const unread = (row) => row.label === "Not found" && Date.parse(row.at || "") > Date.now();

function plState(row) {
  if (unread(row)) return "scheduled";
  if (row.state === "scheduled") return "scheduled";
  if (row.state === "planned") return "planned";
  if (row.state === "draft") return "hand";
  if (row.label === "Gave up" || row.label === "Not found" || row.detail === "invalid schedule date") return "problem";
  if (row.state === "none") return "none";
  // uploaded in private without a release time: waiting for one
  if (row.platform === "youtube" && row.state === "private" && row.id) return "none";
  return "published";
}

function channelList() {
  return channels().filter((c) => c.platform !== "instagram" || data?.videos.some((v) => v.platforms.some((p) => p.platform === "instagram")));
}
const chanKey = (platform, account) => `${platform}:${account}`;
const chanName = (e) => `${NAMES[e.platform]} · ${e.account}`;
const chanColor = (key) => `pl-c${Math.max(0, channels().findIndex((c) => chanKey(c.platform, c.account) === key)) % 6}`;

// one entry per publication (video × channel), with the changes not applied yet laid over it
function buildEntries() {
  plan.entries.clear();
  for (const video of data.videos) {
    for (const row of video.platforms) {
      const account = row.account;
      const id = row.id || null;
      const key = id ? `${row.platform}:${account}:${id}` : `${row.platform}:${account}:f:${video.folder}`;
      const state = plState(row);
      const sent = Boolean(id) && row.platform === "youtube";
      const unsent = !id && Boolean(video.folder) && ["youtube", "tiktok"].includes(row.platform) && ["none", "planned", "problem"].includes(state)
        && row.label !== "Not found";
      const write = canWrite(row.platform, account);
      const entry = {
        key, video, row, id, platform: row.platform, account, folder: video.folder, chan: chanKey(row.platform, account),
        state, at: state === "none" ? null : Date.parse(row.at || "") || null, title: (sent && row.title) || video.title,
        kind: !write || unread(row) ? "locked" : sent ? "sent" : unsent ? "unsent" : "locked",
      };
      entry.canMove = entry.kind !== "locked" && !(sent && state !== "scheduled" && state !== "none")
        && !(sent && state === "none" && row.state !== "private");
      const change = plan.pending.get(key);
      if (change) {
        change.entry = { ...entry };
        if ("title" in change.values) entry.title = change.values.title;
        if ("at" in change.values) {
          entry.at = change.values.at;
          entry.state = entry.at === null ? "none" : sent ? "scheduled" : "planned";
        }
      }
      plan.entries.set(key, entry);
    }
  }
}

const shownEntries = () => {
  const words = $("pl-text").value.toLowerCase().split(/\s+/).filter(Boolean);
  const state = $("pl-state").value;
  return [...plan.entries.values()].filter((e) => (!state || e.state === state)
    && words.every((w) => `${e.title} ${e.folder || ""}`.toLowerCase().includes(w)));
};

// --------------------------------------------------------------------- changes
// what the page shows before any change: from the data (time) or read when the video is opened (texts)
function baseValues(e) {
  const known = plan.details.get(e.key);
  return { ...(known || {}), title: known?.title ?? e.row.title ?? e.video.title, at: plState(e.row) === "none" ? null : Date.parse(e.row.at || "") || null };
}
const valueOf = (e, field) => {
  const change = plan.pending.get(e.key);
  return change && field in change.values ? change.values[field] : baseValues(e)[field];
};

function setValue(e, field, value) {
  let change = plan.pending.get(e.key);
  if (!change) change = { values: {}, base: {}, entry: { ...e, state: plState(e.row) } };
  if (!(field in change.base)) change.base[field] = baseValues(e)[field];
  if (value === change.base[field]) delete change.values[field];
  else change.values[field] = value;
  plan.failed.delete(e.key);
  if (Object.keys(change.values).length) plan.pending.set(e.key, change);
  else plan.pending.delete(e.key);
}

// a video not sent yet has one publish.json: its time is shared by every platform it goes to
const siblings = (e) => (e.kind === "unsent"
  ? [...plan.entries.values()].filter((x) => x.folder === e.folder && x.kind === "unsent")
  : [e]);

function move(e, at, quiet = false) {
  if (!e.canMove) { if (!quiet) toast("This publication cannot be moved.", true); return false; }
  if (at !== null && at < Date.now()) { if (!quiet) toast("That time is past.", true); return false; }
  for (const x of siblings(e)) setValue(x, "at", at);
  return true;
}

const rhythm = () => plStore("vs-rhythm") || {}; // channel -> { days: [0-6], time: "18:00" }

// the next free time of a channel: its rhythm if one is set, otherwise every day at 18:00
function nextFree(chan, from = Date.now(), except = null) {
  const rule = rhythm()[chan] || { days: [0, 1, 2, 3, 4, 5, 6], time: "18:00" };
  const [hours, minutes] = rule.time.split(":").map(Number);
  const day = new Date(from);
  day.setHours(hours, minutes, 0, 0);
  for (let i = 0; i < 400; i++, day.setDate(day.getDate() + 1)) {
    const t = day.getTime();
    if (t < from || t <= Date.now() + 10 * 6e4 || !rule.days.includes(day.getDay())) continue;
    if (![...plan.entries.values()].some((x) => x !== except && x.chan === chan && x.at && Math.abs(x.at - t) < HOUR)) return t;
  }
  return null;
}

// --------------------------------------------------------------------- alerts
function lessonOf(e) {
  for (const link of [e.video.related_to, ...(e.video.links || [])].filter(Boolean)) {
    const lesson = [...plan.entries.values()].find((x) => x.platform === "youtube" && x.video !== e.video
      && (x.id === link || x.video.folder === link));
    if (lesson) return lesson;
  }
  return null;
}
// true when the video the text links to is not yet visible at the time this one goes out
const lessonLate = (e, lesson) => lesson && !["public", "unlisted"].includes(lesson.row.state)
  && (lesson.at === null || (e.at !== null && lesson.at > e.at));

function plAlerts(entries) {
  const out = [];
  const now = Date.now();
  for (const e of entries) {
    if (e.state === "problem") {
      out.push({ level: "bad", text: `${chanName(e)}: “${e.title}”: ${e.row.label.toLowerCase()}${e.row.detail ? ` (${e.row.detail})` : ""}.`, e });
    }
    if (e.at && e.at > now) {
      const lesson = lessonOf(e);
      if (lessonLate(e, lesson)) {
        out.push({ level: "bad", e, text: `“${e.title}” goes out ${moment(e.at)} but links to “${lesson.title}”, ${lesson.at ? `public only ${moment(lesson.at)}` : "which has no date"}.`,
          fix: e.canMove && lesson.at ? ["Move after it", () => move(e, nextFree(e.chan, lesson.at + HOUR, e))] : null });
      }
    }
  }
  const coming = entries.filter((e) => e.at && e.at > now && ["planned", "scheduled"].includes(e.state)).sort((a, b) => a.at - b.at);
  const last = new Map();
  for (const e of coming) {
    const before = last.get(e.chan);
    if (before && e.at - before.at < 4 * HOUR) {
      out.push({ level: "warn", e, text: `${chanName(e)}: “${before.title}” and “${e.title}” go out ${e.at === before.at ? "at the same time" : `${Math.round((e.at - before.at) / HOUR * 10) / 10} h apart`}, ${moment(before.at)}.`,
        fix: e.canMove ? ["Move the second", () => move(e, nextFree(e.chan, e.at + 4 * HOUR, e))] : null });
    }
    last.set(e.chan, e);
  }
  const drafts_ = entries.filter((e) => e.state === "hand").sort((a, b) => (b.at || 0) - (a.at || 0));
  for (const e of drafts_.slice(0, 5)) {
    out.push({ level: "warn", e, text: `TikTok draft to finish on the phone: “${e.title}”.`,
      fix: e.video.tiktok_caption ? ["Copy caption", () => copy(e.video.tiktok_caption)] : null });
  }
  return out;
}

// --------------------------------------------------------------------- drawing
const plEl = (tag, cls, ...children) => el(tag, { class: cls }, ...children);
const plButton = (label, onclick, attrs = {}) => el("button", { type: "button", onclick, ...attrs }, label);

function wire(node, e) {
  node.classList.add("pl-st-" + e.state, chanColor(e.chan));
  if (plan.sel.has(e.key)) node.classList.add("pl-sel");
  if (plan.pending.has(e.key)) node.classList.add("pl-moved");
  if (!e.canMove) node.classList.add("pl-fixed");
  node.tabIndex = 0;
  node.title = [e.title, chanName(e), translate(PL_STATES[e.state]) + (e.at ? ` · ${moment(e.at)}` : ""),
    translate(e.row.detail), e.state === "published" && e.row.views !== undefined ? translate(`${num(e.row.views)} views`) : ""].filter(Boolean).join("\n");
  node.addEventListener("pointerdown", (event) => drag(event, e));
  node.addEventListener("contextmenu", (event) => { event.preventDefault(); plMenu(event.clientX, event.clientY, e); });
  node.addEventListener("keydown", (event) => {
    if (event.key === "Enter") { openSheet(e.key); return; }
    const step = { ArrowLeft: -HOUR, ArrowRight: HOUR }[event.key];
    if (step && e.at && move(e, e.at + step)) { event.preventDefault(); renderPlanner(); }
  });
  return node;
}

function card(e) {
  const when_ = e.at ? (plan.view === "week" ? hm(e.at) : moment(e.at)) : "";
  return wire(plEl("div", "pl-card", e.title, plEl("span", `pl-tag pl-st-${e.state}`, `${PL_MARKS[e.state]} ${translate(PL_STATES[e.state])}`.trim()),
    el("small", {}, [chanName(e), when_, e.state === "published" && e.row.views !== undefined ? `${num(e.row.views)} views` : ""].filter(Boolean).join(" · "))), e);
}

function drawStock() {
  const today = startOfDay(Date.now());
  $("pl-stock").replaceChildren(...channelList().map((c) => {
    const key = chanKey(c.platform, c.account);
    const mine = [...plan.entries.values()].filter((e) => e.chan === key);
    const coming = mine.filter((e) => e.at && e.at > Date.now() && ["planned", "scheduled"].includes(e.state)).sort((a, b) => a.at - b.at);
    const days = Array.from({ length: 14 }, (_, i) => coming.some((e) => e.at >= today + i * DAY && e.at < today + (i + 1) * DAY));
    const waiting = mine.filter((e) => e.state === "none").length;
    const online = mine.filter((e) => e.state === "published").length;
    const scheduled = mine.filter((e) => e.state === "scheduled").length;
    return plEl("div", `pl-stat ${chanColor(key)}`, el("span", { class: "muted" }, `${NAMES[c.platform]} · ${c.account}`),
      el("strong", {}, `${days.filter(Boolean).length} of 14 days covered`),
      plEl("div", "pl-days", days.map((on) => el("span", { class: on ? "on" : "" }))),
      plEl("span", "pl-counts", plEl("b", "pl-tag pl-st-published", translate(`✓ ${online} online`)),
        plEl("b", "pl-tag pl-st-scheduled", translate(`◷ ${scheduled} scheduled`))),
      el("span", { class: "muted" }, `${coming.length ? `Next: ${moment(coming[0].at)}` : "Nothing scheduled"} · ${waiting} waiting`));
  }));
}

function drawAlerts() {
  const list = plAlerts([...plan.entries.values()]);
  const box = $("pl-alerts");
  box.hidden = !list.length;
  box.querySelector("summary").textContent = translate(`To handle (${list.length})`);
  box.querySelector("div").replaceChildren(...list.map((a) => plEl("div", `pl-alert ${a.level}`,
    plButton(a.text, () => { plan.sel = new Set([a.e.key]); if (a.e.at) plan.start = a.e.at - plan.span * DAY / 3; openSheet(a.e.key); }, { class: "pl-link" }),
    a.fix ? plButton(a.fix[0], () => guard(null, async () => { await a.fix[1](); renderPlanner(); })) : null)));
}

function drawPending() {
  const bar = $("pl-pending");
  bar.hidden = !plan.pending.size;
  if (!plan.pending.size) return;
  const changes = [...plan.pending.values()];
  const live = changes.filter((c) => c.entry.kind === "sent" && c.entry.row.state !== "scheduled" && Object.keys(c.values).some((f) => f !== "at")).length;
  const lines = [...plan.pending].slice(0, 4).map(([key, c]) => {
    const what = Object.keys(c.values).map((f) => translate(f === "at" ? (c.values.at === null ? "unscheduled" : moment(c.values.at)) : PL_LABELS[f]));
    const failed = plan.failed.get(key);
    return el("li", { class: failed ? "bad" : "" }, raw(`${c.values.title ?? c.entry.title} → ${what.join(", ")}${failed ? `: ${translate(failed)}` : ""}`));
  });
  $("pl-pending-list").replaceChildren(el("strong", {}, `${changes.length} publication(s) not saved`),
    el("ul", {}, lines, changes.length > 4 ? el("li", {}, `and ${changes.length - 4} more`) : null));
  $("pl-apply").textContent = translate(live ? `Apply (changes ${live} video(s) already online)` : "Apply");
}

function drawTray(entries) {
  const waiting = entries.filter((e) => e.state === "none");
  $("pl-tray").hidden = plan.view === "board";
  $("pl-main").classList.toggle("wide", plan.view === "board");
  $("pl-tray-count").textContent = waiting.length;
  $("pl-tray-list").replaceChildren(...waiting.map(card));
}

const NAME_WIDTH = 290; // the first column, as in style.css

function drawTimeline(entries) {
  const stage = $("pl-stage");
  const inner = plEl("div", "pl-inner");
  stage.replaceChildren(plEl("div", "pl-scroll", inner));
  const width = Math.max(inner.clientWidth - NAME_WIDTH, 560);
  const ms = plan.span * DAY;
  if (plan.start === null) plan.start = startOfDay(Date.now()) - 4 * DAY;
  const x = (t) => (t - plan.start) / ms * width;
  const at = (node, left, w) => { node.style.left = `${left}px`; if (w !== undefined) node.style.width = `${w}px`; return node; };

  const ticks = [];
  const step = plan.span <= 1 ? 2 * HOUR : plan.span <= 2 ? 4 * HOUR : DAY;
  const every = plan.span > 14 ? 3 : 1;
  for (const d = new Date(startOfDay(plan.start)); d.getTime() < plan.start + ms; step === DAY ? d.setDate(d.getDate() + every) : d.setTime(d.getTime() + step)) {
    if (d.getTime() >= plan.start) ticks.push(d.getTime());
  }
  const grid = (lane, labelled) => {
    for (const t of ticks) {
      const midnight = new Date(t).getHours() === 0;
      lane.append(at(el("div", { class: midnight && step < DAY ? "pl-tick day" : "pl-tick" },
        labelled ? (step < DAY && !midnight ? hm(t) : dayName(t)) : ""), x(t)));
    }
  };
  const axis = plEl("div", "pl-lane");
  grid(axis, true);
  inner.append(plEl("div", "pl-row pl-axis",
    el("div", { class: "pl-name muted" }, new Date(plan.start).toLocaleDateString(LOCALE, { month: "long", year: "numeric" })), axis));

  // a tree: the channel, then one line per video carrying it and the Shorts whose text links to it
  const dated = entries.filter((e) => e.at && (plan.published || e.state !== "published"));
  const headOf = (e) => { const lesson = lessonOf(e); return lesson && lesson.chan === e.chan ? lesson : e; };
  const inWindow = (e) => e.at >= plan.start && e.at < plan.start + ms;
  const size = plan.span <= 2 ? 230 : plan.span <= 7 ? 170 : plan.span <= 14 ? 120 : 60;
  for (const c of channelList()) {
    const chan = chanKey(c.platform, c.account);
    const list = dated.filter((e) => e.chan === chan).sort((a, b) => a.at - b.at);
    const visible = list.filter(inWindow);
    const families = [...new Set(visible.map((e) => headOf(e).key))];
    const open = !plan.folded.includes(chan) && families.length > 0;

    // the channel line: every publication as a small mark, and its free slots
    const summary = plEl("div", "pl-lane");
    summary.dataset.chan = chan;
    grid(summary, false);
    for (const e of visible) summary.append(at(wire(plEl("div", "pl-ev pl-mini"), e), x(e.at), 11));
    const rule = rhythm()[chan];
    if (plan.slots && rule && plan.span <= 14) {
      const [hours, minutes] = rule.time.split(":").map(Number);
      for (const d = new Date(Date.now()); d.getTime() < plan.start + ms; d.setDate(d.getDate() + 1)) {
        const t = new Date(d).setHours(hours, minutes, 0, 0);
        if (t < plan.start || !rule.days.includes(d.getDay()) || t <= Date.now() || list.some((e) => Math.abs(e.at - t) < 12 * HOUR)) continue;
        summary.append(at(plButton("+", () => fillSlot(chan, t), { class: "pl-slot", title: `Free slot ${moment(t)}: fill it with the next waiting video` }), x(t), 18));
      }
    }
    const toggle = () => {
      plan.folded = plan.folded.includes(chan) ? plan.folded.filter((k) => k !== chan) : [...plan.folded, chan];
      keepChoices();
      renderPlanner();
    };
    inner.append(plEl("div", `pl-row pl-channel ${chanColor(chan)}`,
      plEl("div", `pl-name pl-edge ${chanColor(chan)}`,
        el("button", { type: "button", class: "pl-head", "aria-expanded": String(open), onclick: toggle }, raw(`${open ? "▾" : "▸"} ${c.account}`)),
        el("small", {}, `${NAMES[c.platform]} · `, `${families.length} video(s)`)),
      summary));
    if (!open) continue;

    for (const key of families) {
      const head = plan.entries.get(key);
      const shorts = [...plan.entries.values()].filter((e) => e !== head && headOf(e) === head);
      const members = visible.filter((e) => headOf(e) === head);
      // a lesson online before the dates shown stays reachable at the left edge
      const early = head.at && head.at < plan.start && (plan.published || head.state !== "published");
      if (early) members.unshift(head);
      const lane = plEl("div", "pl-lane");
      lane.dataset.chan = chan;
      grid(lane, false);
      // one line only: a block is cut at the next one, and pushed right when they share a time
      let right = 0;
      members.forEach((e, i) => {
        const main = e === head && shorts.length > 0;
        const left = Math.max(early && e === head ? 0 : x(e.at), right);
        const next = i + 1 < members.length ? x(members[i + 1].at) : Infinity;
        const w = early && e === head ? 46 : Math.max(main ? 46 : 26, Math.min(size, next - left - 3));
        right = left + w + 3;
        const text = early && e === head ? `◂ ${PL_MARKS[e.state]}`
          : `${main ? "▶ " : ""}${PL_MARKS[e.state]} ${plan.span <= 14 ? `${hm(e.at)} ` : ""}${e.title}`;
        lane.append(at(wire(plEl("div", main ? "pl-ev pl-main-video" : "pl-ev", raw(text)), e), left, w));
      });
      inner.append(plEl("div", "pl-row pl-video",
        plEl("div", `pl-name pl-edge ${chanColor(chan)}`,
          el("button", { type: "button", class: "pl-head", title: head.title, onclick: () => openSheet(head.key) }, raw(head.title)),
          el("small", {}, `${PL_MARKS[head.state]} ${translate(PL_STATES[head.state])}`.trim() + (head.at ? ` · ${moment(head.at)}` : ""),
            shorts.length ? ` · ${translate(`${shorts.length} Short(s)`)}` : "")),
        lane));
    }
  }
  if (Date.now() > plan.start && Date.now() < plan.start + ms) inner.append(at(plEl("div", "pl-now"), NAME_WIDTH + x(Date.now())));
  const legend = plEl("div", "pl-legend", ["scheduled", "planned", "hand", "published", "problem"].map((s) =>
    el("span", {}, el("i", { class: `pl-ev pl-st-${s} pl-c0` }), `${PL_MARKS[s]} ${translate(PL_STATES[s])}`)));
  stage.append(legend);
}

function fillSlot(chan, t) {
  const next = shownEntries().filter((e) => e.chan === chan && e.state === "none" && e.canMove)
    .sort((a, b) => String(a.folder).localeCompare(String(b.folder), "en", { numeric: true }))[0];
  if (!next) { toast("No video waiting for this channel.", true); return; }
  move(next, t);
  renderPlanner();
}

function column(title, list, drop, today, total) {
  const node = plEl("div", today ? "pl-col today" : "pl-col", el("h3", {}, title, el("span", { class: "muted" }, ` ${total ?? list.length}`)), list.map(card));
  node.dataset.drop = drop;
  return node;
}

function drawBoard(entries) {
  const columns = Object.entries(PL_STATES).map(([state, label]) => {
    let list = entries.filter((e) => e.state === state).sort((a, b) => (state === "published" ? (b.at || 0) - (a.at || 0) : (a.at || 0) - (b.at || 0)));
    const total = list.length;
    if (state === "published") list = plan.published ? list.slice(0, 12) : [];
    return column(label, list, `state:${state}`, false, total);
  });
  $("pl-stage").replaceChildren(plEl("div", "pl-cols", columns),
    plEl("p", "muted pl-hint", "Drag from “Not scheduled” to “Scheduled” or “Planned” to take the next free time, and back to remove it."));
}

function drawWeek(entries) {
  const monday = new Date(startOfDay(Date.now()));
  monday.setDate(monday.getDate() - ((monday.getDay() + 6) % 7) + plan.week * 7);
  const days = Array.from({ length: 7 }, (_, i) => {
    const d = new Date(monday);
    d.setDate(d.getDate() + i);
    const from = d.getTime(), to = new Date(d).setDate(d.getDate() + 1);
    return column(d.toLocaleDateString(LOCALE, { weekday: "short", day: "numeric", month: "short" }),
      entries.filter((e) => e.at >= from && e.at < to).sort((a, b) => a.at - b.at), `day:${from}`, from === startOfDay(Date.now()));
  });
  $("pl-stage").replaceChildren(plEl("div", "pl-bar pl-weeknav",
    [["◀ Week", -1], ["This week", 0], ["Week ▶", 1]].map(([label, step]) => plButton(label, () => { plan.week = step ? plan.week + step : 0; renderPlanner(); }))),
  plEl("div", "pl-cols", days));
}

function renderPlanner() {
  if ($("planning").hidden) return;
  if (!data) { $("pl-stage").replaceChildren(plEl("p", "muted pl-hint", "Loading…")); return; }
  buildEntries();
  const entries = shownEntries();
  drawStock();
  drawAlerts();
  drawPending();
  drawTray(entries);
  $("pl-tlbar").hidden = plan.view !== "tl";
  for (const b of $("pl-spans").children) b.classList.toggle("on", Number(b.dataset.days) === plan.span);
  for (const b of $("pl-views").children) b.classList.toggle("on", b.dataset.view === plan.view);
  ({ tl: drawTimeline, board: drawBoard, week: drawWeek })[plan.view](entries);
  // not while something is typed in the sheet
  if (plan.current && !$("pl-sheet").contains(document.activeElement)) drawSheet();
}

// ------------------------------------------------------------------ drag, menu
// a click opens the sheet (Ctrl+click selects), a drag moves the time of the publication or selection
function drag(event, e) {
  if (event.button) return;
  $("pl-menu").hidden = true;
  const x0 = event.clientX, y0 = event.clientY, ghost = $("pl-ghost");
  const touch = event.pointerType !== "mouse";
  let moved = false, target = null;
  const find = (ev) => {
    const under = document.elementFromPoint(ev.clientX, ev.clientY);
    if (!under) return null;
    if (under.closest("#pl-tray")) return { at: null, label: "Unschedule" };
    const col = under.closest(".pl-col");
    if (col) {
      const [kind, value] = col.dataset.drop.split(":");
      if (kind === "day") {
        const before = e.at ? new Date(e.at) : new Date(nextFree(e.chan) || Date.now());
        const t = new Date(Number(value)).setHours(before.getHours(), before.getMinutes(), 0, 0);
        return { col, at: t, label: moment(t) };
      }
      if (value === "none") return { col, at: null, label: "Unschedule" };
      if (value === (e.kind === "sent" ? "scheduled" : "planned")) {
        const t = e.at > Date.now() ? e.at : nextFree(e.chan, Date.now(), e);
        return t ? { col, at: t, label: `Set ${moment(t)}` } : null;
      }
      return null;
    }
    const lane = under.closest(".pl-lane");
    if (lane && !lane.closest(".pl-axis")) {
      if (lane.dataset.chan && lane.dataset.chan !== e.chan) return { label: "Another channel: not possible" };
      const box = lane.getBoundingClientRect(), snap = plan.span <= 2 ? HOUR / 4 : HOUR;
      // on the longer spans a drop changes the day and keeps the time of day
      let t = plan.start + (ev.clientX - box.left) / box.width * plan.span * DAY;
      if (plan.span > 2 && e.at) t = new Date(t).setHours(new Date(e.at).getHours(), new Date(e.at).getMinutes(), 0, 0);
      else t = Math.round(t / snap) * snap;
      return { at: t, label: moment(t) };
    }
    return null;
  };
  const onMove = (ev) => {
    if (!moved && Math.hypot(ev.clientX - x0, ev.clientY - y0) < 6) return;
    moved = true;
    if (touch || !e.canMove) return; // a finger scrolls; the time is typed in the sheet
    for (const c of document.querySelectorAll(".pl-col.over")) c.classList.remove("over");
    target = find(ev);
    target?.col?.classList.add("over");
    ghost.hidden = false;
    ghost.textContent = `${translate(target ? target.label : "Drop on a time")} · ${e.title.slice(0, 40)}`;
    ghost.style.left = `${ev.clientX + 14}px`;
    ghost.style.top = `${ev.clientY + 14}px`;
  };
  const onUp = (ev) => {
    window.removeEventListener("pointermove", onMove);
    window.removeEventListener("pointerup", onUp);
    window.removeEventListener("pointercancel", onUp);
    ghost.hidden = true;
    for (const c of document.querySelectorAll(".pl-col.over")) c.classList.remove("over");
    if (ev.type === "pointercancel") return;
    if (!moved) {
      if (event.ctrlKey || event.metaKey) toggleSelect(e);
      else openSheet(e.key);
      return;
    }
    if (target && target.at !== undefined) {
      const group = plan.sel.has(e.key) ? [...plan.sel].map((k) => plan.entries.get(k)).filter(Boolean) : [e];
      const shift = target.at !== null && e.at !== null ? target.at - e.at : null;
      let kept = 0;
      for (const x of group) {
        const t = x === e || target.at === null ? target.at : shift !== null && x.at ? x.at + shift : nextFree(x.chan, target.at, x);
        if (!move(x, t, group.length > 1)) kept++;
      }
      if (kept && group.length > 1) toast(`${kept} publication(s) of the selection could not move.`, true);
    }
    renderPlanner();
  };
  window.addEventListener("pointermove", onMove);
  window.addEventListener("pointerup", onUp);
  window.addEventListener("pointercancel", onUp);
}

function toggleSelect(e) {
  if (plan.sel.has(e.key)) plan.sel.delete(e.key);
  else plan.sel.add(e.key);
  if (plan.sel.size > 1) openSheet("bulk");
  else { if (plan.current === "bulk") closeSheet(); renderPlanner(); }
}

function plMenu(x, y, e) {
  const menu = $("pl-menu");
  const list = plan.sel.has(e.key) ? [...plan.sel].map((k) => plan.entries.get(k)).filter(Boolean) : [e];
  const act = (label, run) => plButton(label, () => { menu.hidden = true; run(); renderPlanner(); });
  menu.replaceChildren(el("div", { class: "muted" }, list.length > 1 ? `${list.length} publications` : e.title.slice(0, 50)),
    act("Edit", () => openSheet(list.length > 1 ? "bulk" : e.key)),
    act("Move to the next free time", () => list.forEach((v) => move(v, nextFree(v.chan, Date.now(), v), true))),
    act("Shift by one day", () => list.forEach((v) => v.at && move(v, v.at + DAY, true))),
    act("Remove the time", () => list.forEach((v) => move(v, null, true))));
  menu.hidden = false;
  menu.style.left = `${Math.min(x, window.innerWidth - 260)}px`;
  menu.style.top = `${Math.min(y, window.innerHeight - 220)}px`;
}

// ------------------------------------------------------------------------ sheet
// the texts as they are today: on YouTube for a video sent, in publish.json otherwise
async function readDetails(e) {
  if (plan.details.has(e.key)) return;
  if (e.kind === "sent") {
    const v = await api(`/api/youtube/videos/${encodeURIComponent(e.id)}`, undefined, { youtube: e.account });
    plan.details.set(e.key, { title: v.title, description: v.description, tags: v.tags.join(", "), privacy: v.privacy, publishAt: v.publish_at });
  } else if (e.kind === "unsent") {
    const p = await api(`/api/projects/${encodeURIComponent(e.folder)}`, undefined, { [e.platform]: e.account });
    plan.details.set(e.key, e.platform === "youtube"
      ? { title: p.edit.youtube.title, description: p.edit.youtube.description, tags: p.edit.youtube.tags.join(", "), privacy: p.youtube_privacy }
      : { caption: p.edit.tiktok.caption, hashtags: p.edit.tiktok.hashtags.join(" ") });
  }
}

function openSheet(what) {
  plan.current = what;
  if (what !== "bulk") plan.sel = new Set([what]);
  document.activeElement?.blur();
  $("pl-sheet").hidden = false;
  document.body.classList.add("pl-editing");
  renderPlanner();
}

function closeSheet() {
  plan.current = null;
  $("pl-sheet").hidden = true;
  $("pl-sheet").replaceChildren();
  document.body.classList.remove("pl-editing");
}

const PL_LIMITS = { title: 100, description: 5000, caption: 2200, tags: 500 };
function fieldProblem(field, value) {
  if (value === null || value === undefined) return "";
  if (field === "title" && !String(value).trim()) return "The title is empty.";
  if (field === "description" && new TextEncoder().encode(value).length > 5000) return "5,000 bytes at most.";
  if (PL_LIMITS[field] && String(value).length > PL_LIMITS[field]) return `${PL_LIMITS[field]} characters at most.`;
  if (["title", "description", "tags"].includes(field) && /[<>]/.test(value)) return "YouTube refuses < and >.";
  return "";
}

function sheetField(label, control, e, field) {
  const note = el("em", {});
  const box = plEl("label", "pl-field", el("span", {}, label, note), control);
  control.id = `pl-f-${field}`;
  const value = valueOf(e, field);
  control.value = field === "at" ? (value ? localInput(value) : "") : value ?? "";
  const check = () => {
    const current = valueOf(e, field);
    const problem = fieldProblem(field, current);
    box.classList.toggle("bad", Boolean(problem));
    box.classList.toggle("changed", Boolean(plan.pending.get(e.key)?.values && field in plan.pending.get(e.key).values));
    note.textContent = translate(problem) || (PL_LIMITS[field] ? `${String(current ?? "").length} / ${PL_LIMITS[field]}` : "");
  };
  check();
  control.addEventListener("input", () => {
    if (field === "at") {
      const t = control.value ? new Date(control.value).getTime() : null;
      if (t !== null && !(t > Date.now())) return; // being typed, or past
      move(e, t);
    } else {
      setValue(e, field, control.value);
      // making a video visible ends its release time
      if (field === "privacy" && e.kind === "sent" && control.value !== "private" && valueOf(e, "at") && e.state === "scheduled") setValue(e, "at", null);
    }
    renderPlanner();
    check();
    if (field === "title") $("pl-sheet").querySelector("h3").textContent = control.value;
  });
  return box;
}

function walk(step) {
  const list = shownEntries().filter((e) => e.at).sort((a, b) => a.at - b.at);
  if (!list.length) return;
  const index = list.findIndex((e) => e.key === plan.current);
  const next = list[(index + step + list.length) % list.length];
  if (next.at < plan.start || next.at > plan.start + plan.span * DAY) plan.start = next.at - plan.span * DAY / 2;
  openSheet(next.key);
}

function drawSheet() {
  const sheet = $("pl-sheet");
  const top = sheet.scrollTop;
  const close = plButton("Close", () => { closeSheet(); plan.sel.clear(); renderPlanner(); });
  if (plan.current === "bulk") { drawBulk(sheet, close); return; }
  const e = plan.entries.get(plan.current);
  if (!e) { closeSheet(); return; }
  const out = [plEl("div", "pl-bar", plButton("◀ Previous", () => walk(-1)), plButton("Next ▶", () => walk(1)), plEl("span", "pl-grow"), close),
    el("h3", {}, e.title),
    el("div", { class: "muted" }, [chanName(e), PL_STATES[e.state], e.row.detail].filter(Boolean).join(" · "))];
  const note = (text) => plEl("div", "note", text);
  if (e.kind === "locked") {
    out.push(note(unread(e.row) ? "Just sent to YouTube and not read back yet: use Refresh, then edit it."
      : !canWrite(e.platform, e.account) ? "This channel is read only for you."
      : e.platform === "tiktok" && (e.id || e.state === "hand") ? "TikTok has this video: its texts and time can only be changed in the TikTok app."
        : "This publication cannot be changed from here."));
    if (e.at) out.push(el("p", {}, moment(e.at)));
  } else {
    if (e.canMove) out.push(sheetField(e.kind === "unsent" ? "Publication time (the server uploads then)" : "Release time on YouTube",
      el("input", { type: "datetime-local" }), e, "at"));
    else if (e.at) out.push(el("p", { class: "muted" }, `Published ${moment(e.at)}.`));
    if (!plan.details.has(e.key)) {
      out.push(el("p", { class: "muted" }, "Reading the texts…"));
      readDetails(e).then(() => { if (plan.current === e.key) drawSheet(); })
        .catch((error) => toast(error.message, true));
    } else if (e.platform === "youtube") {
      const description = el("textarea", { rows: 8 });
      out.push(sheetField("Title", el("input", { type: "text" }), e, "title"),
        sheetField("Description", description, e, "description"),
        sheetField("Tags, separated by commas", el("input", { type: "text" }), e, "tags"),
        sheetField(e.kind === "unsent" ? "Visibility once uploaded" : "Visibility", select(PL_PRIVACY, valueOf(e, "privacy")), e, "privacy"));
      if (e.state === "scheduled") out.push(note("Choosing Public or Unlisted removes the release time and shows the video right away."));
    } else {
      out.push(sheetField("Caption", el("textarea", { rows: 4 }), e, "caption"),
        sheetField("Hashtags, separated by spaces", el("textarea", { rows: 2 }), e, "hashtags"));
    }
  }
  const checks = [];
  if (e.folder) {
    checks.push([e.video.files?.thumbnail, "Thumbnail on the server"]);
    if (e.video.subtitles?.length) checks.push([true, `Subtitles: ${e.video.subtitles.join(", ")}`]);
    const lesson = lessonOf(e);
    if (lesson) checks.push([!lessonLate(e, lesson), `“${lesson.title}” is visible when this one goes out`]);
  }
  if (checks.length) out.push(el("ul", { class: "pl-checks" }, checks.map(([ok, text]) => el("li", { class: ok ? "ok" : "ko" }, `${ok ? "✓" : "○"} ${text}`))));
  const actions = [];
  if (e.row.id && e.row.views !== undefined) actions.push(plButton("Stats", () => showPerformance(e.video, e.row)));
  if (e.folder) {
    actions.push(plButton("Video info", (ev) => guard(ev.currentTarget, () => showInfo(e.folder))));
    if (e.video.quiz) actions.push(plButton(`Quiz · ${e.video.quiz}`, (ev) => guard(ev.currentTarget, () => showInfo(e.folder, "quiz"))));
  }
  if (safeUrl(e.row.url)) actions.push(link(e.row.url, "Open"));
  const undo = plButton("Undo changes to this one", () => { plan.pending.delete(e.key); plan.failed.delete(e.key); undo.blur(); renderPlanner(); }, { disabled: !plan.pending.has(e.key) });
  out.push(plEl("div", "pl-bar", actions, undo));
  sheet.replaceChildren(...out.filter(Boolean));
  sheet.scrollTop = top;
}

function drawBulk(sheet, close) {
  const list = [...plan.sel].map((k) => plan.entries.get(k)).filter(Boolean);
  const inputs = {
    find: el("input", { type: "text", placeholder: "Text to find" }), replace: el("input", { type: "text", placeholder: "Replace with" }),
    line: el("input", { type: "text", placeholder: "For example a link" }), tag: el("input", { type: "text", placeholder: "#NewTag" }),
    privacy: select([["", "Do not change"], ...PL_PRIVACY], ""), shift: el("input", { type: "number", value: 0 }),
  };
  const field = (label, ...controls) => plEl("label", "pl-field", el("span", {}, label), controls);
  const preview = plButton(`Preview on ${list.length} publications`, (ev) => guard(ev.currentTarget, async () => {
    const texts = inputs.find.value || inputs.line.value || inputs.tag.value || inputs.privacy.value;
    let skipped = 0;
    for (const e of list) {
      if (e.kind === "locked") { skipped++; continue; }
      if (texts) await readDetails(e);
      const youtube = e.platform === "youtube";
      if (inputs.find.value) {
        for (const f of youtube ? ["title", "description"] : ["caption"]) {
          const before = valueOf(e, f);
          if (before) setValue(e, f, before.split(inputs.find.value).join(inputs.replace.value));
        }
      }
      if (inputs.line.value) { const f = youtube ? "description" : "caption"; setValue(e, f, `${valueOf(e, f)}\n${inputs.line.value}`.trim()); }
      if (inputs.tag.value) { const f = youtube ? "description" : "hashtags"; setValue(e, f, `${valueOf(e, f)} ${inputs.tag.value}`.trim()); }
      if (inputs.privacy.value && youtube) setValue(e, "privacy", inputs.privacy.value);
      const days = Number(inputs.shift.value);
      if (days && e.at && !move(e, e.at + days * DAY, true)) skipped++;
    }
    ev.target.blur();
    renderPlanner();
    toast(skipped ? `Previewed; ${skipped} publication(s) could not change.` : "Previewed: check, then Apply.");
  }));
  sheet.replaceChildren(plEl("div", "pl-bar", plEl("span", "pl-grow"), close), el("h3", {}, `Edit ${list.length} publications together`),
    el("ul", { class: "pl-checks" }, list.map((e) => el("li", {}, `${e.title} (${chanName(e)})`))),
    field("Replace in titles and texts", inputs.find, inputs.replace), field("Add a line at the end of the text", inputs.line),
    field("Add a hashtag", inputs.tag), field("YouTube visibility", inputs.privacy), field("Shift the time by (days)", inputs.shift), preview);
}

// ------------------------------------------------------------------------ apply
function requestFor(change) {
  const { entry: e, values, base } = change;
  const body = {};
  for (const field of ["title", "description", "tags", "caption", "hashtags"]) if (field in values) body[field] = values[field];
  if (e.kind === "sent") {
    if ("privacy" in values) body.privacy = values.privacy;
    if ("at" in values) body.publish_at = values.at === null ? "" : new Date(values.at).toISOString();
    const expected = {};
    for (const field of ["title", "description", "privacy"]) if (field in body) expected[field] = base[field];
    if ("tags" in body) expected.tags = base.tags ? base.tags.split(", ") : [];
    if ("publish_at" in body) expected.publish_at = base.at ? new Date(base.at).toISOString() : null;
    return [`/api/youtube/videos/${encodeURIComponent(e.id)}`, { ...body, expected }, "overwrite"];
  }
  if ("privacy" in values) body.youtube_privacy = values.privacy;
  if ("at" in values) body.schedule = values.at === null ? "" : isoLocal(values.at);
  return [`/api/projects/${encodeURIComponent(e.folder)}`, { ...body, platform: e.platform }, "confirm_past"];
}

async function applyPlan() {
  const todo = [...plan.pending];
  const bad = todo.find(([, c]) => Object.entries(c.values).some(([f, v]) => fieldProblem(f, v)));
  if (bad) { if (plan.entries.has(bad[0])) openSheet(bad[0]); toast("Fix the field in red first.", true); return; }
  const visible = todo.filter(([, c]) => c.entry.kind === "sent" && (c.values.privacy === "public" || c.values.privacy === "unlisted")).length;
  if (visible && !window.confirm(translate(`${visible} video(s) will become visible on YouTube right away. Continue?`))) return;
  const unscheduled = todo.filter(([, c]) => c.values.at === null).length;
  if (unscheduled && !window.confirm(translate(`${unscheduled} publication(s) will lose their time. Continue?`))) return;
  let done = 0;
  for (const [key, change] of todo) {
    const [path, body, force] = requestFor(change);
    const scope = { [change.entry.platform]: change.entry.account };
    try {
      try {
        await api(path, body, scope);
      } catch (error) {
        if (!error.confirm || !window.confirm(`${change.entry.title}\n\n${translate(error.message)}`)) throw error;
        await api(path, { ...body, [force]: true }, scope);
      }
      plan.pending.delete(key);
      plan.failed.delete(key);
      plan.details.delete(key);
      done++;
    } catch (error) {
      plan.failed.set(key, error.message);
    }
  }
  await load("cached");
  renderPlanner();
  if (plan.failed.size) toast(`${done} saved, ${plan.failed.size} refused: see the list.`, true);
  else toast(`${done} change(s) saved.`);
}

// -------------------------------------------------------- spread, rhythm, .ics
function spreadDialog() {
  const waiting = shownEntries().filter((e) => e.state === "none" && e.canMove && (plan.sel.size < 2 || plan.sel.has(e.key)))
    .sort((a, b) => String(a.folder || a.title).localeCompare(String(b.folder || b.title), "en", { numeric: true }));
  const first = el("input", { type: "date", required: true, value: localInput(Date.now() + DAY).slice(0, 10) });
  const every = el("input", { type: "number", min: 1, max: 60, value: 1, required: true });
  const time = el("input", { type: "time", value: "18:00", required: true });
  const form = el("form", {},
    el("p", { class: "muted" }, `${waiting.length} waiting publication(s) of the channels and filters shown, each channel on its own, in folder order. A video going to several platforms keeps one time.`),
    field("First day", first), field("One every (days)", every), field("At", time),
    el("button", { type: "submit", class: "primary", disabled: !waiting.length }, "Preview"));
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const count = new Map(), done = new Set();
    for (const e of waiting) {
      if (done.has(e.key)) continue;
      const index = count.get(e.chan) || 0;
      const t = new Date(`${first.value}T${time.value}`);
      t.setDate(t.getDate() + index * Math.max(1, Number(every.value)));
      if (!move(e, t.getTime(), true)) continue;
      count.set(e.chan, index + 1);
      for (const x of siblings(e)) done.add(x.key);
    }
    plan.sel.clear();
    plan.start = startOfDay(Date.now()) - 2 * DAY;
    plan.view = "tl";
    $("dialog").close();
    renderPlanner();
    if (!done.size) toast("Nothing moved: choose a time to come.", true);
  });
  openDialog("Spread over days", form);
}

function rhythmDialog() {
  const rules = rhythm();
  const rows = channelList().map((c) => {
    const key = chanKey(c.platform, c.account);
    const days = [1, 2, 3, 4, 5, 6, 0].map((d) => ({ d, box: el("input", { type: "checkbox", checked: rules[key]?.days.includes(d) }) }));
    const time = el("input", { type: "time", value: rules[key]?.time || "18:00", "aria-label": `Time, ${c.account}` });
    return { key, days, time, node: el("fieldset", { class: "pl-rhythm" }, el("legend", {}, `${NAMES[c.platform]} · ${c.account}`),
      days.map(({ d, box }) => el("span", {}, box, ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"][d])), time) };
  });
  const form = el("form", {}, el("p", { class: "muted" }, "The days and time you publish on each channel: empty times show as free slots on the timeline. Kept in this browser. No day ticked: no slot."),
    rows.map((r) => r.node), el("button", { type: "submit", class: "primary" }, "Save"));
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    for (const r of rows) {
      const days = r.days.filter((x) => x.box.checked).map((x) => x.d);
      if (days.length) rules[r.key] = { days, time: r.time.value || "18:00" };
      else delete rules[r.key];
    }
    plStore("vs-rhythm", rules);
    $("dialog").close();
    renderPlanner();
  });
  openDialog("Publication rhythm", form);
}

function downloadCalendar() {
  const stamp = (t) => new Date(t).toISOString().replace(/[-:]|\.\d{3}/g, "");
  const text = (s) => s.replace(/[\\;,]/g, "\\$&").replace(/\n/g, "\\n");
  const coming = shownEntries().filter((e) => e.at > Date.now() && ["planned", "scheduled"].includes(e.state));
  if (!coming.length) { toast("Nothing scheduled to put in a calendar.", true); return; }
  const lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//video-studio//planning//EN",
    ...coming.flatMap((e) => ["BEGIN:VEVENT", `UID:${e.key.replace(/[^\w-]/g, "-")}@video-studio`, `DTSTAMP:${stamp(Date.now())}`,
      `DTSTART:${stamp(e.at)}`, `DTEND:${stamp(e.at + HOUR / 2)}`, `SUMMARY:${text(`${e.title} (${chanName(e)})`)}`, "END:VEVENT"]),
    "END:VCALENDAR"];
  download("video-studio-planning.ics", `${lines.join("\r\n")}\r\n`);
}

// ----------------------------------------------------------------------- start
function resetPlanner() {
  plan.sel.clear();
  plan.details.clear();
  closeSheet();
}

const keepChoices = () => plStore("vs-planning", { view: plan.view, span: plan.span, folded: plan.folded, published: plan.published, slots: plan.slots });

function initPlanner() {
  const saved = plStore("vs-planning") || {};
  for (const key of ["view", "span", "folded", "published", "slots"]) if (saved[key] !== undefined) plan[key] = saved[key];
  const keep = keepChoices;
  const redraw = () => { keep(); renderPlanner(); };
  $("pl-state").append(...Object.entries(PL_STATES).map(([value, label]) => el("option", { value }, label)));
  for (const b of $("pl-views").children) b.addEventListener("click", () => { plan.view = b.dataset.view; redraw(); });
  $("pl-spans").append(...PL_SPANS.map(([label, days]) => {
    const b = plButton(label, () => {
      const middle = (plan.start ?? Date.now()) + plan.span * DAY / 2;
      plan.span = days;
      plan.start = days <= 2 ? startOfDay(Date.now()) : middle - days * DAY / 2;
      redraw();
    });
    b.dataset.days = days;
    return b;
  }));
  const zoom = (step) => () => {
    const index = PL_SPANS.findIndex(([, days]) => days === plan.span);
    $("pl-spans").children[Math.min(PL_SPANS.length - 1, Math.max(0, index + step))].click();
  };
  $("pl-zoom-in").addEventListener("click", zoom(-1));
  $("pl-zoom-out").addEventListener("click", zoom(1));
  $("pl-prev").addEventListener("click", () => { plan.start -= plan.span * DAY / 2; redraw(); });
  $("pl-next").addEventListener("click", () => { plan.start += plan.span * DAY / 2; redraw(); });
  $("pl-today").addEventListener("click", () => { plan.start = startOfDay(Date.now()) - (plan.span > 2 ? 2 * DAY : 0); redraw(); });
  for (const [id, key] of [["pl-published", "published"], ["pl-slots", "slots"]]) {
    $(id).classList.toggle("on", plan[key]);
    $(id).addEventListener("click", () => { plan[key] = !plan[key]; $(id).classList.toggle("on", plan[key]); redraw(); });
  }
  $("pl-unfold").addEventListener("click", () => { plan.folded = []; redraw(); });
  $("pl-fold").addEventListener("click", () => { plan.folded = channelList().map((c) => chanKey(c.platform, c.account)); redraw(); });
  $("pl-text").addEventListener("input", renderPlanner);
  $("pl-state").addEventListener("change", renderPlanner);
  $("pl-spread").addEventListener("click", spreadDialog);
  $("pl-rhythm").addEventListener("click", rhythmDialog);
  $("pl-ics").addEventListener("click", downloadCalendar);
  $("pl-apply").addEventListener("click", (e) => guard(e.currentTarget, applyPlan));
  $("pl-cancel").addEventListener("click", () => { plan.pending.clear(); plan.failed.clear(); document.activeElement?.blur(); renderPlanner(); });
  document.addEventListener("pointerdown", (e) => { if (!$("pl-menu").contains(e.target)) $("pl-menu").hidden = true; });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || $("dialog").open) return;
    $("pl-menu").hidden = true;
    if (plan.current) { closeSheet(); plan.sel.clear(); renderPlanner(); }
  });
  window.addEventListener("resize", () => { if (plan.view === "tl") renderPlanner(); });
  window.addEventListener("beforeunload", (e) => { if (plan.pending.size) e.preventDefault(); });
}
