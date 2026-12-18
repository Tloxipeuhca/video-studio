"use strict";
// Every text coming from the platforms is inserted with textContent (never as HTML).

const NAMES = { youtube: "YouTube", tiktok: "TikTok", instagram: "Instagram" };
const $ = (id) => document.getElementById(id);
const drafts = new Map(); // reply being typed, per thread: survives a re-render
let data = null;
let watch = null; // YouTube watch statistics, loaded after the page
let openComments = null; // { videoId, title, threads } while the comments dialog is open

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === null || value === undefined || value === false) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "class") node.className = value;
    else if (key === "style") node.style.cssText = value; // set by script: the page policy refuses a style attribute written in the markup
    else if (key === "value") node.value = value;
    else node.setAttribute(key, value === true ? "" : ["title", "placeholder", "aria-label", "alt"].includes(key) ? translate(value) : value);
  }
  node.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false).map((c) => (typeof c === "string" ? translate(c) : c)));
  return node;
}

const num = (n) => (n === null || n === undefined ? "—" : n.toLocaleString(LOCALE));
const when = (iso) => {
  const d = new Date(iso);
  if (!iso || Number.isNaN(d.getTime())) return "";
  return d.toLocaleString(LOCALE, iso.length === 10 ? { dateStyle: "medium" } : { dateStyle: "medium", timeStyle: "short" });
};
// 10,141 -> 10.1k, 1,200,000 -> 1.2M (below 10,000 the full number); the full number is in the title
const short = (n) => {
  if (n === null || n === undefined) return "—";
  const round = (x) => (x >= 100 ? Math.round(x) : Math.round(x * 10) / 10);
  const abs = Math.abs(n);
  if (abs >= 1e6 || Math.round(abs / 1e3) >= 1000) return `${round(n / 1e6)}M`; // 999,999 -> 1M, not 1000k
  if (abs >= 1e4) return `${round(n / 1e3)}k`;
  return num(n);
};
const delta = (n, format = num) => (n ? el("span", { class: n > 0 ? "delta" : "delta neg" }, ` ${n > 0 ? "+" : ""}${format(n)}`) : null);
const safeUrl = (url) => (typeof url === "string" && url.startsWith("https://") ? url : null);
const link = (url, label) => (safeUrl(url) ? el("a", { href: url, target: "_blank", rel: "noopener" }, label) : null);

// a label with a shorter form for phones (style.css shows one of the two)
const both = (wide, narrow) => [el("span", { class: "wide" }, wide), el("span", { class: "narrow" }, narrow)];

function toast(message, bad = false) {
  const box = $("toast");
  // a modal dialog covers the page: the message must be inside it to be seen
  ($("dialog").open ? $("dialog") : document.body).append(box);
  box.textContent = translate(message);
  box.className = bad ? "bad" : "";
  box.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { box.hidden = true; }, bad ? 9000 : 3500);
}

// ---------------------------------------------------------------------- accounts
// The channels shown are the ones ticked in the "Channels" list; the address follows
// (?youtube=ChannelA,ChannelB&tiktok=ChannelA) without reloading the page, and opening such an address
// ticks them. The page asks the server for one channel at a time (?only=<platform>, the account in a
// header) and merges the answers: the figures only count the channels shown.
// The server checks every request again: what is shown here is only what the user may see.
const PLATFORMS = ["youtube", "tiktok", "instagram"];
let selected = {}; // platform -> accounts ticked (in the order of the list)
let accountInfo = null; // /api/accounts
let generation = 0; // changes with the selection: an answer for an older one is dropped
const owner = new Map(); // "platform:id" -> account the video was read on

const channels = () => PLATFORMS.flatMap((p) => (selected[p] || []).map((account) => ({ platform: p, account })));
// errors that only a new authorization of the channel fixes
const TOKEN_ERROR = /authorization needed|invalid_grant|no tiktok token|refresh token expired|access_token_invalid|no longer gives its channel/i;
const manyOf = (platform) => (selected[platform] || []).length > 1; // then the rows and tiles name the channel
const scopeFor = (platform, id) => (owner.has(`${platform}:${id}`) ? { [platform]: owner.get(`${platform}:${id}`) } : undefined);

const accountQuery = () => {
  const query = new URLSearchParams();
  for (const p of PLATFORMS) if (selected[p]?.[0]) query.set(p, selected[p][0]);
  return query.size ? `?${query}` : "";
};
// a link in a <video> or <img> cannot carry a header: the account goes in the address
const mediaUrl = (folder, kind) => `/media/${encodeURIComponent(folder)}/${kind}${accountQuery()}`;

async function initAccounts() {
  accountInfo = await api("/api/accounts");
  const params = new URLSearchParams(window.location.search);
  const fromAddress = PLATFORMS.some((p) => params.has(p));
  let wanted = null; // platform -> names asked
  if (fromAddress) {
    wanted = Object.fromEntries(PLATFORMS.map((p) => [p, (params.get(p) || "").split(",").map((n) => n.trim()).filter(Boolean)]));
  } else {
    try { wanted = JSON.parse(localStorage.getItem("vs-channels")); } catch { wanted = null; }
  }
  for (const p of PLATFORMS) {
    const list = accountInfo[p].accounts;
    if (wanted && Array.isArray(wanted[p])) {
      const names = [];
      for (const asked of wanted[p]) {
        const found = list.find((a) => a.name.toLowerCase() === String(asked).toLowerCase());
        if (found) names.push(found.name);
        else if (fromAddress) toast(`${NAMES[p]} account "${asked}" is not available.`, true);
      }
      selected[p] = list.map((a) => a.name).filter((n) => names.includes(n));
    } else {
      // first visit: the default account, or the first one this user may see
      const first = list.find((a) => a.name === accountInfo[p].default) || list[0];
      selected[p] = first ? [first.name] : [];
    }
  }
  syncUrl();
  buildPicker();
}

function syncUrl() {
  const asked = Object.fromEntries(PLATFORMS.map((p) => [p, selected[p] || []]));
  try { localStorage.setItem("vs-channels", JSON.stringify(asked)); } catch { /* private window */ }
  const url = new URL(window.location.href);
  for (const p of PLATFORMS) url.searchParams.set(p, asked[p].join(",")); // an empty value: nothing of that platform
  window.history.replaceState(null, "", url); // the address can be shared; the page stays
  const names = [...new Set(channels().map((c) => c.account))];
  fillChannelFilter();
  writeFilterUrl(); // a channel no longer ticked leaves the filter too
  document.title = names.length ? `video-studio — ${names.join(" / ")}` : "video-studio";
  const label = $("chan-label");
  if (label) {
    label.textContent = translate(names.length ? `Channels: ${names.join(", ")}` : "Channels: none");
    label.removeAttribute("title"); // the details are in the page tooltip (channelDetails)
  }
}

function buildPicker() {
  const box = $("accounts");
  box.replaceChildren();
  const groups = PLATFORMS.filter((p) => accountInfo[p].accounts.length);
  if (groups.length === 0 || channelCount() < 2) return; // nothing to choose from
  const panel = el("div", { class: "chan-panel" }, groups.map((p) => el("fieldset", {},
    el("legend", {}, NAMES[p]),
    accountInfo[p].accounts.map((a) => el("label", { class: "chan" },
      el("input", {
        type: "checkbox", checked: (selected[p] || []).includes(a.name),
        onchange: (e) => toggleChannel(p, a.name, e.target.checked),
      }),
      el("span", {}, a.label ? `${a.name} — ${a.label}` : a.name),
      a.write ? null : el("span", { class: "readonly", title: "You can look, not change" }, "read only"))))));
  const picker = el("details", { class: "chan-picker" }, detailed(el("summary", { id: "chan-label" }, "Channels"), "channels", channelDetails, { hoverOnly: true }), panel);
  box.append(picker);
  document.addEventListener("pointerdown", (e) => { if (!picker.contains(e.target)) picker.open = false; });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") picker.open = false; });
  syncUrl();
}

// what the fixed-width button cannot show: every channel ticked, by platform (page tooltip)
function channelDetails() {
  const rows = PLATFORMS.filter((p) => (selected[p] || []).length).map((p) => el("div", { class: "chanline" },
    el("span", { class: `plat ${p}` }, NAMES[p]), el("span", {}, selected[p].join(", "))));
  return [tipHead("Channels shown", `${channels().length} ticked`, ""),
    ...(rows.length ? rows : [nothing("No channel ticked: open the list to tick some.")])];
}

const channelCount = () => PLATFORMS.reduce((n, p) => n + accountInfo[p].accounts.length, 0);

let selectionTimer = null;
function toggleChannel(platform, account, on) {
  const names = new Set(selected[platform] || []);
  if (on) names.add(account); else names.delete(account);
  selected[platform] = accountInfo[platform].accounts.map((a) => a.name).filter((n) => names.has(n));
  syncUrl();
  clearTimeout(selectionTimer); // several ticks in a row make one reload
  selectionTimer = setTimeout(() => resetPage().catch(() => {}), 300);
}

async function resetPage() {
  generation += 1;
  if ($("dialog").open) $("dialog").close();
  hideTip();
  // nothing of the previous selection must stay on screen
  data = null; watch = null; openComments = null; audiences.clear(); owner.clear();
  reports = null; reportsError = null; perf = null; details.clear(); drafts.clear();
  resetPlanner();
  for (const id of ["tiles", "list", "errors", "pending", "next", "related"]) $(id).replaceChildren();
  $("updated").textContent = "Loading…";
  await start();
}

// ------------------------------------------------------------------------- API
// scope: the account to use for some platforms ({youtube: "ChannelA"}); otherwise the first one ticked
async function api(path, body, scope) {
  const options = { redirect: "manual", headers: {} };
  if (body !== undefined) {
    options.method = "POST";
    options.headers = { "Content-Type": "application/json", "X-VS-Request": "1" };
    options.body = JSON.stringify(body);
  }
  for (const p of PLATFORMS) {
    const account = scope?.[p] ?? selected[p]?.[0];
    if (account) options.headers[`X-VS-Account-${p}`] = account;
  }
  const res = await fetch(path, options);
  if (res.type === "opaqueredirect" || res.status === 401) {
    // sign-in expired: a full page load goes through the login page again (typed replies are lost)
    if (!drafts.size || window.confirm(translate("Your session has expired. Sign in again? Unsent replies will be lost."))) {
      window.location.reload();
    }
    throw new Error("Session expired.");
  }
  const isJson = (res.headers.get("Content-Type") || "").startsWith("application/json");
  const payload = isJson ? await res.json() : { error: (await res.text()).slice(0, 300) };
  if (!res.ok) {
    const error = new Error(payload.error || `HTTP ${res.status}`);
    error.confirm = payload.confirm;
    throw error;
  }
  return payload;
}

async function guard(button, action) {
  if (button) { button.disabled = true; button.classList.add("busy"); }
  try {
    await action();
  } catch (e) {
    toast(e.message, true);
  } finally {
    if (button) { button.disabled = false; button.classList.remove("busy"); }
  }
}

// one request per channel ticked, then one page: videos by folder, each row tagged with its account
async function load(refresh) {
  const mine = generation;
  const parts = await Promise.all(channels().map(async (c) =>
    ({ c, d: await api(`/api/dashboard?refresh=${refresh}&only=${c.platform}`, undefined, { [c.platform]: c.account }) })));
  if (mine !== generation) return; // the selection changed meanwhile
  data = mergeDashboards(parts);
  render();
}

function mergeDashboards(parts) {
  const merged = { collected_at: null, errors: [], totals: [], accounts: [], pending: [], comments: new Map(), videos: [], broken: new Set() };
  const byFolder = new Map();
  for (const { c, d } of parts) {
    const label = manyOf(c.platform) ? `${NAMES[c.platform]} ${c.account}` : null;
    if (d.collected_at && (!merged.collected_at || d.collected_at < merged.collected_at)) merged.collected_at = d.collected_at;
    if (d.errors.some((e) => TOKEN_ERROR.test(e))) merged.broken.add(`${c.platform}:${c.account}`);
    merged.errors.push(...d.errors.map((e) => (label ? `${label}: ${e}` : e)));
    if (d.totals[c.platform]) merged.totals.push({ ...c, t: d.totals[c.platform] });
    if (d.accounts[c.platform]) merged.accounts.push({ ...c, a: d.accounts[c.platform] });
    merged.pending.push(...d.pending.map((x) => ({ ...x, account: c.account })));
    if (c.platform === "youtube") merged.comments.set(c.account, { todo: d.pending.length, total: d.comments_total || 0 });
    for (const item of d.videos) {
      const rows = item.platforms.filter((r) => r.platform === c.platform).map((r) => ({ ...r, account: c.account }));
      if (!rows.length) continue;
      for (const r of rows) if (r.id) owner.set(`${r.platform}:${r.id}`, c.account);
      const known = byFolder.get(item.folder);
      if (known) {
        known.platforms.push(...rows);
        known.youtube_id = known.youtube_id || item.youtube_id;
      } else {
        const video = { ...item, platforms: rows };
        byFolder.set(item.folder, video);
        merged.videos.push(video);
      }
    }
  }
  // each channel answers alone: a platform the video was never sent to (nothing planned) is left out once another row shows
  for (const v of merged.videos) {
    const unsent = (r) => r.state === "none" && r.label === "Local";
    if (v.platforms.some((r) => !unsent(r))) v.platforms = v.platforms.filter((r) => !unsent(r));
  }
  if (parts.length > 1) {
    // newest first by publication date, as the server does for one channel (the earliest publication of the video)
    for (const v of merged.videos) {
      const published = v.platforms.map((r) => r.published).filter(Boolean).sort();
      if (published.length) v.date = published[0];
    }
    merged.videos.sort((a, b) => String(b.date || "").localeCompare(String(a.date || "")));
  }
  return merged;
}

async function loadWatch() {
  const mine = generation;
  const result = { available: false, reason: "YouTube is not shown.", videos: {} };
  for (const account of selected.youtube || []) {
    const w = await api("/api/youtube/analytics?only=youtube", undefined, { youtube: account });
    if (w.available) { result.available = true; Object.assign(result.videos, w.videos); } else if (!result.available) result.reason = w.reason;
  }
  if (mine !== generation) return;
  watch = (selected.youtube || []).length ? result : null;
  render();
}

// ------------------------------------------------------------------------ page
function sparkline(values) {
  if (!values || values.length < 2) return null;
  const ns = "http://www.w3.org/2000/svg", w = 110, h = 26;
  const lo = Math.min(...values), span = Math.max(...values) - lo || 1;
  const points = values.map((v, i) =>
    `${(i * w / (values.length - 1)).toFixed(1)},${(h - 2 - (v - lo) / span * (h - 4)).toFixed(1)}`).join(" ");
  const svg = document.createElementNS(ns, "svg");
  for (const [k, v] of Object.entries({ viewBox: `0 0 ${w} ${h}`, width: w, height: h, class: "spark", "aria-label": "views trend",
    preserveAspectRatio: "none" })) {
    svg.setAttribute(k, v);
  }
  const line = document.createElementNS(ns, "polyline");
  for (const [k, v] of Object.entries({ points, fill: "none", stroke: "currentColor", "stroke-width": "1.5" })) {
    line.setAttribute(k, v);
  }
  svg.append(line);
  return svg;
}

// one figure of a channel tile; details: [key, build] for the tooltip of this figure only
function channelFigure(label, count, base, change, details) {
  const node = el("div", { class: "fig" },
    el("div", { class: "label" }, label),
    el("div", { class: "value", title: num(count) }, short(count)),
    el("div", { class: "muted" }, base),
    change ? el("div", { class: "muted change" }, delta(change, short), " in 24 h") : null);
  return details ? detailed(node, details[0], details[1]) : node;
}

// -------------------------------------------------------- details of the tiles
// Shown while the mouse is over a tile, or after a tap or Enter on it.
let tip = null; // { key, anchor, build } of the details shown
const tipBox = el("div", { id: "tip", role: "tooltip", hidden: true });
let tipTimer = null;

function placeTip() {
  const r = tip.anchor.getBoundingClientRect();
  const screen = document.documentElement.clientWidth;
  const width = Math.min(380, screen - 20);
  tipBox.style.width = `${width}px`;
  tipBox.style.left = `${Math.max(10, Math.min(r.left, screen - width - 10)) + window.scrollX}px`;
  const height = tipBox.offsetHeight;
  const above = r.bottom + 6 + height > window.innerHeight && r.top - 6 - height > 0;
  tipBox.style.top = `${(above ? r.top - 6 - height : r.bottom + 6) + window.scrollY}px`;
}

function fillTip() {
  const [head, ...rest] = [tip.build()].flat(Infinity).filter(Boolean);
  tipBox.replaceChildren(head, el("div", { class: "tipbody" }, rest));
  placeTip();
}

function showTip(next) {
  clearTimeout(tipTimer);
  tip?.anchor.removeAttribute("aria-describedby");
  tip = next;
  tip.anchor.setAttribute("aria-describedby", "tip");
  tipBox.hidden = false;
  fillTip();
}

function hideTip() {
  clearTimeout(tipTimer);
  tip?.anchor.removeAttribute("aria-describedby");
  tip = null;
  tipBox.hidden = true;
}

const hideSoon = () => { clearTimeout(tipTimer); tipTimer = setTimeout(hideTip, 250); }; // time to reach the box

// hoverOnly: the element already does something when clicked (the platform name copies the link)
function detailed(node, key, build, { hoverOnly = false, delay = 0 } = {}) {
  const mine = { key, anchor: node, build };
  node.classList.add("detailed");
  node.tabIndex = 0;
  node.addEventListener("pointerenter", (e) => {
    if (e.pointerType !== "mouse") return;
    clearTimeout(tipTimer);
    if (delay) tipTimer = setTimeout(() => showTip(mine), delay); // crossing a list opens nothing
    else showTip(mine);
  });
  node.addEventListener("pointerleave", (e) => { if (e.pointerType === "mouse") hideSoon(); });
  let keyboard = false; // leaving the tile closes only what the keyboard opened: a tap must stay
  node.addEventListener("focus", () => { if (node.matches(":focus-visible")) { keyboard = true; showTip(mine); } });
  node.addEventListener("blur", () => { if (keyboard) hideSoon(); keyboard = false; });
  if (!hoverOnly) {
    node.addEventListener("click", (e) => { // touch: a second tap closes
      if (e.pointerType !== "mouse" && tip?.key === key) hideTip();
      else showTip(mine);
    });
    node.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); showTip(mine); } });
  }
  if (tip?.key === key) queueMicrotask(() => showTip(mine)); // the page was redrawn while it was open
  return node;
}

const audiences = new Map(); // account -> { at, result }: YouTube audience, read when first asked for

function withAudience(content, account) {
  const known = audiences.get(account);
  if (!known || Date.now() - known.at > (known.result?.available === false ? 60000 : 600000)) {
    const mine = generation;
    const entry = { at: Date.now(), result: known?.result };
    audiences.set(account, entry);
    const store = (result) => { if (mine === generation) { entry.result = result; if (tip) fillTip(); } };
    api("/api/youtube/audience?only=youtube", undefined, { youtube: account }).then(store)
      .catch((e) => store({ available: false, reason: e.message }));
  }
  const audience = audiences.get(account)?.result;
  if (!audience) return el("p", { class: "muted" }, "Loading…");
  if (!audience.available) return el("p", { class: "muted" }, audience.reason);
  return [content(audience), el("p", { class: "muted" },
    audience.until ? `YouTube Analytics, data up to ${when(audience.until)}.` : "YouTube Analytics has no data yet.")];
}

const heading = (text) => el("h4", {}, text);
const nothing = (text) => el("p", { class: "muted" }, text);
const countryName = (code) => (/^[A-Z]{2}$/.test(code) ? new Intl.DisplayNames([LANG], { type: "region" }).of(code) : code);

// coloured title of the details: the colour tells the platform
function tipHead(title, subtitle, platform) {
  return el("div", { class: `tiphead ${platform}` }, el("strong", {}, title), subtitle ? el("span", {}, subtitle) : null);
}

// the main figures, in large: [label, value, note]
function keys(items) {
  return el("div", { class: "keys" }, items.map(([label, value, note]) => el("div", { class: "key" },
    el("span", { class: "keylabel" }, label), el("strong", {}, value), note ? el("span", { class: "keynote" }, note) : null)));
}

function bar(share, series) {
  const fill = el("span", { class: `fill ${series}` });
  fill.style.width = `${Math.max(share * 100, share > 0 ? 1.5 : 0)}%`; // set by script: allowed by the page policy
  return el("span", { class: "track" }, fill);
}

// one value per line, with a bar proportional to the largest one: [label, value, text]
function bars(items) {
  const largest = Math.max(...items.map(([, value]) => value), 1);
  return el("div", { class: "bars" }, items.map(([label, value, text]) => el("div", { class: "barline" },
    el("span", { class: "barlabel" }, label), bar(value / largest, "s3"), el("strong", {}, text))));
}

// rows of YouTube Analytics (ageGroup, gender, viewerPercentage): one bar per age and gender
function ageBars(rows) {
  if (rows === null || rows === undefined) return nothing("Age and gender not available.");
  const shown = rows.filter((r) => r.viewerPercentage > 0);
  if (!shown.length) return nothing("Not enough viewers yet for YouTube to give ages and genders.");
  const genders = [["male", "Men", "s1"], ["female", "Women", "s2"], ["user_specified", "Other", "s3"]]
    .filter(([g]) => shown.some((r) => r.gender === g));
  const ages = [...new Set(shown.map((r) => r.ageGroup))].sort();
  const largest = Math.max(...shown.map((r) => r.viewerPercentage));
  return el("div", { class: "bars ages" },
    el("div", { class: "legend" }, genders.map(([, label, series]) => el("span", {}, el("i", { class: series }), label))),
    ages.map((age) => el("div", { class: "agegroup" },
      el("span", { class: "barlabel" }, age.replace("age", "").replace("-", "–")),
      el("div", {}, genders.map(([g, label, series]) => {
        const value = shown.find((r) => r.ageGroup === age && r.gender === g)?.viewerPercentage;
        return el("div", { class: "barline", title: `${label}, ${age.replace("age", "")}` },
          bar((value || 0) / largest, series), el("strong", {}, value ? `${value.toFixed(1)} %` : "–"));
      })))));
}

const countryBars = (rows) => bars(rows.map((r) => [countryName(r.country), r.views, num(r.views)]));

function subscriberDetails(account) {
  return [tipHead("Subscribers", `YouTube channel ${account}`, "youtube"), withAudience((a) => [
    heading("Gained and lost"),
    a.changes.length ? table(["Day", "Gained", "Lost"],
      a.changes.map((d) => [when(d.day), num(d.subscribersGained), num(d.subscribersLost)])) : nothing("No change recorded yet."),
    heading("Videos that brought subscribers"),
    a.videos === null ? nothing("Not available.") : a.videos.length
      ? table(["Video", "Gained"], a.videos.map((v) => [v.title, num(v.gained)])) : nothing("None from a video's watch page."),
    heading("Who"),
    a.names === null ? nothing("Not available.") : a.names.length ? el("p", {}, a.names.join(", "))
      : nothing("YouTube only names the subscribers whose subscriptions are public: none of yours."),
  ], account)];
}

function viewerDetails(account) {
  return [tipHead("Who watches", `YouTube channel ${account}`, "youtube"), withAudience((a) => [
    heading("Age and gender of viewers"), ageBars(a.viewers),
    heading("Countries, in views"),
    a.countries?.length ? countryBars(a.countries) : nothing("No data yet."),
  ], account)];
}

function followerDetails(a) {
  return [
    tipHead("Followers", "TikTok account", "tiktok"),
    keys([["Followers", num(a.followers), a.delta24 ? `${a.delta24 > 0 ? "+" : ""}${num(a.delta24)} in 24 h` : "no change in 24 h"],
      ["Likes in total", num(a.likes)], ["Public videos", num(a.videos), `following ${num(a.following)}`]]),
    a.history.length > 1 ? [heading(`Followers since ${when(a.since)}`), sparkline(a.history)] : null,
    nothing("TikTok's API gives numbers only: no names, ages or countries. See TikTok Studio in the app."),
  ];
}

function copyIcon() {
  const svg = svgNode("svg", { viewBox: "0 0 16 16", width: 13, height: 13, class: "copyicon", "aria-hidden": "true" });
  svg.append(svgNode("rect", { x: 5.5, y: 5.5, width: 8, height: 8, rx: 1.5 }),
    svgNode("path", { d: "M10.5 3.5V3a1 1 0 0 0-1-1H3.5a1.5 1.5 0 0 0-1.5 1.5v6a1 1 0 0 0 1 1h.5" }));
  return svg;
}

// the name of the platform copies the link of the video, to share it
function platformName(video, p) {
  const url = safeUrl(p.url);
  const name = NAMES[p.platform];
  if (!url) return el("span", { class: `plat ${p.platform}` }, name);
  const button = el("button", {
    type: "button", class: `plat ${p.platform}`, title: hasDetails(p) ? null : "Copy video link",
    "aria-label": `Copy the ${name} video link`,
    onclick: (e) => guard(null, async () => {
      await navigator.clipboard.writeText(url);
      toast(`${name} video link copied.${p.state === "private" ? " The video is private: only you can open it." : ""}`);
    }),
  }, name, copyIcon());
  // the mouse shows the figures of the video; a click still copies its link
  return hasDetails(p) ? detailed(button, `${p.platform} ${p.id} name`, () => videoDetails(video, p), { hoverOnly: true, delay: 300 }) : button;
}

function platformRow(video, p) {
  const stats = p.views === undefined ? null : el("div", { class: "stats" },
    hasDetails(p) ? detailed(el("button", { type: "button", class: "info", "aria-label": `Figures of the ${NAMES[p.platform]} video` }, "i"),
      `${p.platform} ${p.id} info`, () => videoDetails(video, p)) : null,
    el("span", {}, `${num(p.views)} views`, delta(p.delta24)),
    el("span", {}, `${num(p.likes)} likes`),
    p.shares === null || p.shares === undefined ? null : el("span", {}, `${num(p.shares)} shares`),
    sparkline(p.trend),
    p.stale ? el("span", { class: "muted" }, "(old values)") : null,
    watchSummary(p));

  const actions = el("div", { class: "actions" });
  const statsButton = () => el("button", { type: "button", onclick: () => showPerformance(video, p) }, "Stats");
  if (p.platform === "youtube" && p.id) {
    actions.append(
      el("button", { type: "button", onclick: () => showComments(p.id, p.title || video.title, p.account) },
        `Comments (${num(p.comments)})`,
        p.pending ? el("span", { class: "count" }, `${p.pending} to answer`) : null),
      statsButton(),
      el("button", { type: "button", onclick: (e) => guard(e.currentTarget, () => editVideo(p.id)) }, "Edit"));
  } else if (p.platform === "tiktok" && p.id) {
    actions.append(el("button", { type: "button", class: p.comments ? null : "wide", onclick: () => tiktokComments(p) },
      `Comments (${num(p.comments)})`), statsButton());
  }
  actions.append(link(p.url, "Open") || "");

  return el("div", { class: hasDetails(p) ? "row" : "row light" },
    platformName(video, p),
    el("div", { class: "vis" }, el("span", { class: `badge ${p.state}` }, p.label),
      manyOf(p.platform) ? el("span", { class: "muted" }, p.account) : null,
      p.detail ? el("span", { class: "muted" }, p.detail) : null),
    stats || el("div", {}),
    actions);
}

// what can be played, in the order of preference: the platforms' own players (public videos, or
// unlisted on YouTube), then the file kept on the server
const ALLOW = "autoplay; encrypted-media; picture-in-picture; fullscreen";
const EMBEDS = {
  youtube: {
    states: ["public", "unlisted"],
    url: (id) => `https://www.youtube-nocookie.com/embed/${id}?autoplay=1&rel=0&playsinline=1`,
  },
  tiktok: { states: ["public"], url: (id) => `https://www.tiktok.com/player/v1/${id}?autoplay=1&rel=0` },
};

function sources(video) {
  const list = [];
  for (const [platform, embed] of Object.entries(EMBEDS)) {
    const row = video.platforms.find((p) => p.platform === platform && p.id && embed.states.includes(p.state));
    if (row) list.push({ name: platform, label: NAMES[platform], row, url: embed.url(encodeURIComponent(row.id)) });
  }
  if (video.files?.video) {
    list.push({ name: "file", label: "Server file", url: mediaUrl(video.folder, "video") });
  }
  return list;
}

// the flag shown for a subtitle language, and its name
const LANGUAGES = { fr: ["fr", "French"], en: ["us", "English"], de: ["de", "German"], es: ["es", "Spanish"],
  zh: ["cn", "Chinese"], hi: ["in", "Hindi"] };

function flag(code) {
  const [image, name] = LANGUAGES[code.split("-")[0]] || [null, code];
  return image
    ? el("img", { class: "flag", src: `/flags/${image}.svg`, alt: name, title: `${name} subtitles` })
    : el("span", { class: "muted" }, code);
}

// quiz and subtitles of a project, on its card
function extras(video) {
  if (!video.quiz && !video.subtitles?.length) return null;
  return el("div", { class: "extras" },
    video.quiz ? el("button", { type: "button", class: "quizcount", onclick: (e) => guard(e.currentTarget, () => showInfo(video.folder, "quiz")) },
      `Quiz · ${video.quiz}`) : null,
    video.subtitles?.length ? el("button", { type: "button", class: "flags", "aria-label": "Subtitles",
      onclick: (e) => guard(e.currentTarget, () => showInfo(video.folder, "subtitles")) }, video.subtitles.map(flag)) : null);
}

function thumbnail(video) {
  // YouTube has no public picture of a private or scheduled video: the one kept on the server then
  const seen = video.platforms.some((p) => p.platform === "youtube" && EMBEDS.youtube.states.includes(p.state));
  let src = null;
  if (video.youtube_id && (seen || !video.files?.thumbnail)) src = `https://i.ytimg.com/vi/${encodeURIComponent(video.youtube_id)}/mqdefault.jpg`;
  else if (video.files?.thumbnail) src = mediaUrl(video.folder, "thumbnail");
  if (!src && !sources(video).length) return null;
  const wide = video.platforms.map((p) => p.ratio).find(Boolean) >= 1;
  return el("button", { type: "button", class: wide ? "thumb" : "thumb tall", "aria-label": `Play ${video.title}`, onclick: () => showPlayer(video) },
    src ? el("img", { alt: "", loading: "lazy", src, onerror: (e) => e.target.remove() }) : null,
    el("span", { class: "playmark", "aria-hidden": "true" }, "▶"));
}

function videoCard({ video, rows, note }) {
  const tools = el("div", { class: "actions" },
    video.folder
      ? el("button", { type: "button", onclick: (e) => guard(e.currentTarget, () => showInfo(video.folder)) }, both("Video info", "Info")) : null,
    video.tiktok_caption
      ? el("button", { type: "button", onclick: (e) => guard(e.currentTarget, () => copy(video.tiktok_caption)) }, both("Copy TikTok caption", "Copy caption")) : null,
    removedButtons(video, rows, ""));
  return el("article", {},
    el("div", { class: "vhead" }, thumbnail(video),
      el("div", { class: "grow" },
        el("h3", {}, el("button", { type: "button", class: "title", onclick: () => showPlayer(video) }, video.title)),
        el("div", { class: "muted" }, when(video.date),
          el("span", { class: "wide" }, ` · ${video.folder || "no project folder"}`), note ? ` · ${note}` : null),
        extras(video)),
      tools),
    rows.map((p) => platformRow(video, p)));
}

// The popup takes the proportions of the video, as large as the window allows.
const DEFAULT_RATIO = 9 / 16;
const MINIMUM_WIDTH = { tiktok: 325 }; // narrower, TikTok's own screens do not fit: drawn at this size, then scaled
let playing = null; // { source, stage, element, ratio, retries, reloading } while the player is open
const phone = window.matchMedia("(max-width: 640px)"); // same limit as style.css: dialogs fill the screen

function fitPlayer() {
  if (!playing?.stage.isConnected) return;
  const { source, stage, element, ratio } = playing;
  const dialog = $("dialog");
  const widest = phone.matches ? window.innerWidth - 16 : Math.min(window.innerWidth - 20, 1100) - 34;
  let width = 0, height = 0;
  for (let pass = 0; pass < 3; pass++) { // the title and buttons may wrap once the width changes
    stage.style.height = "0px";
    const around = dialog.querySelector(".dhead").offsetHeight + $("dbody").offsetHeight;
    height = Math.max(window.innerHeight - (phone.matches ? 2 : 32) - around, 200);
    width = height * ratio;
    if (width > widest) { width = widest; height = width / ratio; }
    dialog.style.width = `${Math.round(Math.max(width, Math.min(340, widest))) + 34}px`;
    stage.style.width = `${width}px`;
    stage.style.height = `${height}px`;
  }
  const drawn = Math.max(width, MINIMUM_WIDTH[source] || 0);
  element.style.width = `${drawn}px`;
  element.style.height = `${drawn / ratio}px`;
  element.style.transform = `scale(${width / drawn})`;
}

// TikTok often refuses the file to the first player of a browser session: loading it again works
window.addEventListener("message", (e) => {
  if (playing?.source !== "tiktok" || e.origin !== "https://www.tiktok.com" || e.source !== playing.element.contentWindow) return;
  const current = playing;
  if (e.data?.type === "onPlayerReady") current.reloading = false;
  if (!["onPlayerError", "onError"].includes(e.data?.type) || current.reloading) return;
  if (current.retries >= 2) {
    $("player-note").textContent = translate("TikTok does not play this video here: use “Open on TikTok” or “Server file”.");
    $("player-note").hidden = false;
    fitPlayer();
    return;
  }
  current.retries += 1;
  current.reloading = true;
  setTimeout(() => { if (playing === current) current.element.src = current.element.src; }, 600);
});
window.addEventListener("resize", fitPlayer);

function showPlayer(video, chosen) {
  const available = sources(video);
  const source = available.find((s) => s.name === chosen) || available[0]; // YouTube first
  openComments = null;
  const known = source?.row?.ratio || video.platforms.map((p) => p.ratio).find(Boolean) || DEFAULT_RATIO;
  let element = null;
  if (source?.name === "file") {
    element = el("video", {
      class: "player", controls: true, autoplay: true, playsinline: true, src: source.url,
      poster: video.files.thumbnail ? mediaUrl(video.folder, "thumbnail") : null,
      onerror: () => toast("The browser cannot play this file.", true),
      onloadedmetadata: (e) => { // the file knows its exact proportions
        if (playing?.element !== e.target || !e.target.videoHeight) return;
        playing.ratio = e.target.videoWidth / e.target.videoHeight;
        fitPlayer();
      },
    });
  } else if (source) {
    element = el("iframe", {
      class: "player", title: `${source.label}: ${video.title}`, allow: ALLOW, scrolling: "no",
      referrerpolicy: "strict-origin-when-cross-origin", // YouTube refuses a player without referrer
      src: source.url,
    });
  }
  const tabs = available.map((s) => el("button", {
    type: "button", class: s === source ? "tab active" : "tab", "aria-pressed": String(s === source),
    onclick: () => showPlayer(video, s.name),
  }, s.name === "file" ? both("Server file", "File") : s.label));
  const stage = element ? el("div", { class: "stage" }, element) : null;
  openDialog(video.title,
    el("div", { class: "playerbar" }, tabs.length > 1 ? tabs : null,
      el("span", { class: "grow" }),
      source?.row ? link(source.row.url, both(`Open on ${source.label}`, "Open")) : null,
      video.folder ? el("button", { type: "button", onclick: (e) => guard(e.currentTarget, () => showInfo(video.folder)) }, both("Video info", "Info")) : null),
    stage || el("p", { class: "muted" }, "Nothing to play: no public video on a platform and no file on the server."),
    el("p", { id: "player-note", class: "muted", hidden: true }));
  if (!stage) return;
  $("dialog").classList.add("playerbox");
  playing = { source: source.name, stage, element, ratio: known, retries: 0, reloading: false };
  fitPlayer();
}

// ---------------------------------------------------------------- filter, sort
const STATUS = {
  upcoming: ["planned", "none", "scheduled"], local: ["none", "planned"], draft: ["draft"], public: ["public"],
  private: ["private", "unlisted", "restricted"],
};
// Videos removed from YouTube: hidden unless "Deleted" is shown
let showDeleted = false;
try { showDeleted = localStorage.getItem("vs-deleted") === "1"; } catch { /* no storage */ }
const deletedCount = () => (data?.videos || []).filter((v) => v.deleted).length;
function setShowDeleted(on) {
  showDeleted = on;
  try { localStorage.setItem("vs-deleted", on ? "1" : "0"); } catch { /* private window */ }
  if ($("f-deleted")) $("f-deleted").checked = on;
  renderList();
}
// the YouTube line of a video that YouTube no longer lists (or that was marked deleted): mark it, or send it again
const removedRow = (video, rows) => video.folder && rows.find((p) => p.platform === "youtube" && (p.state === "deleted" || p.label === "Not found"));
async function markRemoved(video, row, action) {
  const ask = action === "delete"
    ? `Remove "${video.title}" from the list? It is already gone from YouTube: it leaves this list and is not sent again.`
    : `Send "${video.title}" to YouTube again? The server publishes it at its planned date.`;
  if (!window.confirm(translate(ask))) return;
  const path = `/api/projects/${encodeURIComponent(video.folder)}/publication`, body = { platform: "youtube", action };
  const scope = { youtube: row.account };
  try {
    await api(path, body, scope);
  } catch (error) {
    if (!error.confirm || !window.confirm(`${translate(error.message)}\n\n${translate("Continue?")}`)) throw error;
    await api(path, { ...body, confirm_past: true }, scope);
  }
  toast(action === "delete" ? "Removed from the list." : "Back in the queue: the server will publish it.");
  await load("cached");
}
function removedButtons(video, rows, cls) {
  const row = removedRow(video, rows);
  if (!row) return null;
  const run = (action) => (e) => guard(e.currentTarget, () => markRemoved(video, row, action));
  return [row.state === "deleted" ? null : el("button", { type: "button", class: cls, onclick: run("delete") }, "Remove from the list"),
    el("button", { type: "button", class: cls, onclick: run("republish") }, "Publish again")];
}
const total = (rows, pick) => {
  const values = rows.map(pick).filter((v) => v !== null && v !== undefined);
  return values.length ? values.reduce((a, b) => a + b, 0) : null;
};
// likes, comments and shares per view, from the same figures on both platforms (YouTube shares come
// from YouTube Analytics): null until all three are known
function engagementOf(r) {
  const m = reportOf(r.platform, r.id)?.metrics;
  return m?.likes && m?.comments && m?.shares ? (m.likes.value + m.comments.value + m.shares.value) / 1000 : null;
}

// value of a video for each sort, over the platforms shown; null goes to the end of the list
const SORTS = {
  delta: { value: (rows) => total(rows, (r) => r.delta24), text: (v) => `${v > 0 ? "+" : ""}${num(v)} views in 24 h` },
  views: { value: (rows) => total(rows, (r) => r.views), text: (v) => `${num(v)} views` },
  engagement: {
    value: (rows) => { // mean of the platforms, weighted by their views
      const seen = rows.filter((r) => r.views > 0 && engagementOf(r) !== null);
      return seen.length ? total(seen, (r) => engagementOf(r) * r.views) / total(seen, (r) => r.views) : null;
    },
    text: (v) => `engagement ${(v * 100).toFixed(1)} %`,
  },
  watched: {
    value: (rows) => {
      const values = rows.map((r) => (r.platform === "youtube" ? watch?.videos?.[r.id]?.averageViewPercentage : null))
        .filter((v) => v !== null && v !== undefined);
      return values.length ? Math.max(...values) : null;
    },
    text: (v) => `${Math.round(v)} % watched on average`,
  },
  pending: { value: (rows) => total(rows, (r) => r.pending), text: (v) => `${num(v)} to answer` },
};
const FILTERS = { "f-status": "all", "f-platform": "all", "f-format": "all", "f-sort": "date", "f-pending": false };
let linkedChannel = null; // "Channel" filter of the address, until the channels are known

function selection() {
  const status = $("f-status").value, platform = $("f-platform").value, sort = SORTS[$("f-sort").value];
  const channel = $("f-channel").value; // "all", or "<platform>:<account>" among the channels ticked
  const words = $("f-text").value.toLowerCase().split(/\s+/).filter(Boolean);
  const list = [];
  const format = $("f-format").value;
  for (const video of data.videos) {
    if (video.deleted && !showDeleted) continue;
    if (format !== "all" && video.format !== format) continue;
    const rows = video.platforms.filter((p) => (platform === "all" || p.platform === platform)
      && (channel === "all" || `${p.platform}:${p.account}` === channel));
    const haystack = [video.title, video.folder, video.tiktok_caption].join(" ").toLowerCase();
    if (!rows.length || !words.every((w) => haystack.includes(w))) continue;
    if (status !== "all" && !rows.some((r) => STATUS[status].includes(r.state))) continue;
    if ($("f-pending").checked && !rows.some((r) => r.pending > 0)) continue;
    const value = sort ? sort.value(rows) : null;
    list.push({ video, rows, value, note: sort && value !== null ? sort.text(value) : null });
  }
  // stable sort: equal values keep the newest first
  if (sort) list.sort((a, b) => (a.value === null) - (b.value === null) || (b.value ?? 0) - (a.value ?? 0));
  return list;
}

// A lesson with its Shorts folded under it (the Shorts whose text sends to the lesson): the lesson shows its own
// figures, and the total of its Shorts in grey. A Short whose lesson is not in the list stays on its own.
const openGroups = new Set(); // YouTube id of the lessons unfolded
const groupSetting = () => { try { return localStorage.getItem("vs-group") !== "0"; } catch { return true; } };
const sumOf = (items, key) => items.reduce((t, i) => t + i.rows.reduce((u, r) => u + (r[key] || 0), 0), 0);

function groupedCards(list) {
  const lessonOf = (item) => item.video.format === "short" ? item.video.related_to || item.video.links?.[0] : null;
  // a lesson is found by its folder (related_to, works before it is online) or by its YouTube id (link in the text)
  const lessons = new Map(list.filter((i) => i.video.format !== "short")
    .flatMap((i) => [[i.video.youtube_id, i], [i.video.folder, i]].filter(([k]) => k)));
  const kids = new Map();
  for (const item of list) {
    const id = lessonOf(item);
    const lesson = id && lessons.get(id);
    if (lesson) kids.set(lesson, [...(kids.get(lesson) || []), item]);
  }
  const cards = [];
  for (const item of list) {
    const id = lessonOf(item);
    if (id && lessons.has(id)) continue; // shown under its lesson
    const shorts = kids.get(item);
    if (!shorts) { cards.push(videoCard(item)); continue; }
    const key = item.video.youtube_id || item.video.folder;
    const sum = (k) => num(sumOf(shorts, k));
    const details = el("details", { class: "shorts", open: openGroups.has(key) || undefined,
      ontoggle: (e) => { if (e.target.open) openGroups.add(key); else openGroups.delete(key); } },
      el("summary", {}, `${shorts.length} Shorts`,
        el("span", { class: "muted" }, ` · ${sum("views")} ${translate("views")} · ${sum("likes")} ${translate("likes")} ${translate("(Shorts together)")}`)),
      shorts.map(videoCard));
    const card = videoCard(item);
    card.append(details);
    cards.push(card);
  }
  return cards;
}

function renderList() {
  if (!data) return;
  const list = selection();
  const notice = watch && !watch.available ? el("div", { class: "note" }, watch.reason) : null;
  const empty = data.videos.length ? "No video matches these filters." : "No video yet.";
  if (tblView() === "table") {
    // the filters of the columns replace the filter bar: every video of the channels shown goes to the table
    renderTable(data.videos.filter((video) => showDeleted || !video.deleted).map((video) => ({ video, rows: video.platforms })));
    $("list").querySelector(".note")?.remove();
    if (notice) $("list").prepend(notice);
  } else {
    $("list").replaceChildren(...[notice].filter(Boolean),
      ...(list.length ? ($("f-group").checked ? groupedCards(list) : list.map(videoCard)) : [el("p", { class: "muted" }, empty)]));
  }
  $("f-count").textContent = translate(list.length === data.videos.length ? `${list.length} video(s)` : `${list.length} of ${data.videos.length}`);
  $("f-count").classList.toggle("all", list.length === data.videos.length);
  // after the details of the new lines have taken over: close those whose line is gone
  queueMicrotask(() => { if (tip && !tip.anchor.isConnected) hideTip(); });
  const active = Object.entries(FILTERS)
    .filter(([id, fallback]) => (id === "f-pending" ? $(id).checked : $(id).value) !== fallback).length;
  const shown = active + ($("f-channel").value !== "all" ? 1 : 0);
  $("f-toggle").textContent = translate(shown ? `Filters (${shown})` : "Filters");
}

// the "Channel" filter offers the channels ticked in the list (hidden when there is only one)
function fillChannelFilter() {
  const select = $("f-channel"), before = linkedChannel ?? select.value;
  if (channels().length) linkedChannel = null;
  const options = channels().map((c) => el("option", { value: `${c.platform}:${c.account}` }, `${NAMES[c.platform]} · ${c.account}`));
  select.replaceChildren(el("option", { value: "all" }, "All"), ...options);
  select.value = options.some((o) => o.value === before) ? before : "all";
  $("f-channel-label").hidden = options.length < 2;
}

// the choice is a convenience of this browser: the page works without it
function saveFilters() {
  const values = Object.fromEntries(Object.keys(FILTERS).map((id) => [id, id === "f-pending" ? $(id).checked : $(id).value]));
  try { localStorage.setItem("vs-filters", JSON.stringify(values)); } catch { /* private window */ }
  writeFilterUrl();
}

// the filters are in the address too (f-status -> status, the search -> q): a reload keeps them and
// the link shows the same list to someone else; a default value is left out
function writeFilterUrl() {
  const page = tabOfPath(window.location.pathname);
  if (page && page !== "videos") return; // the other pages have no list filters in their address
  const url = new URL(window.location.href);
  const put = (key, value) => { if (value) url.searchParams.set(key, value); else url.searchParams.delete(key); };
  for (const [id, fallback] of Object.entries(FILTERS)) {
    const value = id === "f-pending" ? $(id).checked : $(id).value;
    put(id.slice(2), value === fallback ? "" : value === true ? "1" : value);
  }
  const channel = linkedChannel ?? $("f-channel").value;
  put("channel", channel === "all" ? "" : channel);
  put("q", $("f-text").value);
  try { window.history.replaceState(null, "", url); } catch { /* too many changes at once */ }
}

// the filters of a shared link or a reload; null for a bare address (the browser's own choice then)
function addressFilters() {
  const params = new URLSearchParams(window.location.search);
  const keys = [...PLATFORMS, ...Object.keys(FILTERS).map((id) => id.slice(2)), "channel", "q"];
  if (!keys.some((key) => params.has(key))) return null;
  $("f-text").value = params.get("q") || "";
  linkedChannel = params.get("channel");
  return Object.fromEntries(Object.keys(FILTERS).map((id) => {
    const value = params.get(id.slice(2));
    return [id, id === "f-pending" ? value === "1" : value];
  }));
}

function applyFilters(values) {
  for (const [id, fallback] of Object.entries(FILTERS)) {
    const value = values?.[id] ?? fallback;
    if (id === "f-pending") $(id).checked = value === true;
    else $(id).value = [...$(id).options].some((o) => o.value === value) ? value : fallback;
  }
}

async function copy(text, what = "Caption") {
  await navigator.clipboard.writeText(text);
  toast(`${what} copied.`);
}

// the next publications, as in the model: date, channel and title, with a link to the planning
function upcomingCard() {
  const soon = (data.videos || []).flatMap((v) => v.platforms.filter((p) => p.state === "scheduled" && p.at).map((p) => ({ v, p })))
    .sort((a, b) => String(a.p.at).localeCompare(String(b.p.at))).slice(0, 4);
  return el("div", { class: "tile upcoming" },
    el("div", { class: "uphead" }, el("strong", {}, "Next releases"),
      el("a", { href: "/planning", onclick: (e) => { e.preventDefault(); showTab("planning"); renderPlanner(); } }, "Open the planning")),
    soon.length ? soon.map(({ v, p }) => el("div", { class: "uprow" }, el("span", { class: "muted when" }, when(p.at)),
      el("b", { class: "lang" }, p.account || NAMES[p.platform]), el("span", {}, p.title || v.title)))
      : el("div", { class: "muted" }, "Nothing scheduled."));
}

function render() {
  $("updated").textContent = translate(data.collected_at ? `Counters of ${when(data.collected_at)}` : "No collection yet");
  $("errors").replaceChildren(...data.errors.map((e) => el("div", { class: "warn" }, e)));
  const tiles = [];
  // one tile per channel: its views and its subscribers/followers side by side, each with its own details
  const keyed = new Map();
  for (const row of [...data.totals, ...data.accounts]) {
    const key = `${row.platform}:${row.account}`;
    keyed.set(key, { ...keyed.get(key), platform: row.platform, account: row.account, ...(row.t ? { t: row.t } : { a: row.a }) });
  }
  for (const { platform, account, t, a } of keyed.values()) {
    const youtube = platform === "youtube"; // subscribers; no "following" or account likes
    const figures = [];
    if (t) {
      figures.push(channelFigure("Views", t.views, `${t.videos} video(s) · ${short(t.likes)} likes`, t.delta24,
        youtube ? [`viewers ${account}`, () => viewerDetails(account)] : null));
    }
    if (a) {
      figures.push(channelFigure(youtube ? "Subscribers" : "Followers", a.followers,
        youtube ? `${short(a.videos)} public video(s)` : `following ${short(a.following)} · ${short(a.likes)} likes`, a.delta24,
        [`${platform} ${account}`, youtube ? () => subscriberDetails(account) : () => followerDetails(a)]));
    }
    const comments = youtube ? data.comments.get(account) : null;
    if (comments) figures.push(channelFigure("Comments to answer", comments.todo, `out of ${num(comments.total)} collected`));
    const broken = data.broken.has(`${platform}:${account}`);
    const state = broken ? "authorization to renew" : "authorization OK";
    // the colour of the title tells the platform, its tooltip names it
    tiles.push(el("div", { class: `tile channel ${broken ? "broken" : comments?.todo ? "todo" : "healthy"}`, onclick: () => tableFilterChannel(platform, account) },
      el("div", { class: `chantitle plat ${platform}`, title: `${NAMES[platform]} · ${account} · ${state}` }, manyOf(platform) ? account : NAMES[platform]),
      el("div", { class: "figures" }, figures)));
  }
  if (!channels().length) tiles.push(el("p", { class: "muted" }, "No channel ticked: open the Channels list."));
  if (tip && !tiles.some((t) => t.classList.contains("detailed"))) hideTip();
  $("tiles").replaceChildren(...tiles, upcomingCard());
  renderList();
  $("pending-count").textContent = data.pending.length;
  $("pending-count").hidden = !data.pending.length;
  // do not rebuild the list while a reply is being typed there
  if (!$("pending").contains(document.activeElement)) renderPending();
  renderPlanner();
  renderRelated();
}

function renderPending() {
  const items = data.pending.map((c) => el("article", {},
    el("div", { class: "muted" }, c.video_title),
    commentBlock(c, { likes: c.likes }),
    replyBox(c.id, "", async () => { await load("cached"); renderPending(); }, c.account),
    el("div", { class: "actions" },
      el("button", { type: "button", onclick: () => showComments(c.video_id, c.video_title, c.account) }, "See the whole thread"),
      link(c.url, "Open on YouTube"))));
  $("pending").replaceChildren(...(items.length ? items : [el("p", { class: "muted" }, "No comment waiting for an answer.")]),
    el("p", { class: "muted" }, "TikTok comments are not listed: the TikTok API does not give access to them."));
}

// -------------------------------------------------------------------- comments
function commentBlock(c, extra = {}) {
  const avatar = safeUrl(c.avatar) ? el("img", { class: "avatar", src: c.avatar, alt: "", onerror: (e) => e.target.remove() }) : null;
  const likes = extra.likes ?? c.likes;
  return el("div", { class: c.mine ? "comment mine" : "comment" },
    el("div", { class: "chead" }, avatar, el("strong", {}, c.author),
      el("span", { class: "muted" }, [when(c.published), c.edited ? "edited" : "", likes ? `${likes} like(s)` : ""].filter(Boolean).join(" · "))),
    el("div", { class: "ctext" }, raw(c.text)));
}

function replyBox(threadId, prefill, after, account) {
  const area = el("textarea", { rows: 2, maxlength: 10000, placeholder: "Public reply…", "data-thread": threadId });
  area.value = drafts.get(threadId) ?? prefill;
  area.addEventListener("input", () => {
    if (area.value.trim()) drafts.set(threadId, area.value);
    else drafts.delete(threadId);
  });
  const send = el("button", { type: "button", class: "primary" }, "Reply publicly");
  const submit = () => {
    if (send.disabled) return;
    const text = area.value.trim();
    if (!text) { toast("Type a reply first.", true); return; }
    guard(send, async () => {
      await api(`/api/youtube/comments/${encodeURIComponent(threadId)}/reply`, { text }, { youtube: account });
      drafts.delete(threadId);
      area.value = "";
      area.blur();
      toast("Reply posted.");
      await after();
    });
  };
  send.addEventListener("click", submit);
  area.addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) submit(); });
  return el("div", { class: "replybox" }, area, send);
}

function ownActions(comment, node) {
  if (!comment.mine) return node;
  const edit = () => {
    const area = el("textarea", { rows: 3, maxlength: 10000 });
    area.value = comment.text;
    const save = el("button", { type: "button", class: "primary" }, "Save");
    save.addEventListener("click", () => guard(save, async () => {
      await api(`/api/youtube/comments/${encodeURIComponent(comment.id)}/edit`, { text: area.value }, { youtube: openComments?.account });
      toast("Comment updated.");
      await reloadComments();
    }));
    node.replaceChildren(el("div", { class: "replybox" }, area, save,
      el("button", { type: "button", onclick: () => reloadComments().catch((e) => toast(e.message, true)) }, "Cancel")));
    area.focus();
  };
  const remove = (e) => {
    if (!window.confirm(translate(`Delete your comment permanently?\n\n${comment.text}`))) return;
    guard(e.currentTarget, async () => {
      await api(`/api/youtube/comments/${encodeURIComponent(comment.id)}/delete`, {}, { youtube: openComments?.account });
      toast("Comment deleted.");
      await reloadComments();
    });
  };
  node.append(el("div", { class: "actions" }, el("button", { type: "button", onclick: edit }, "Edit"),
    el("button", { type: "button", class: "danger", onclick: remove }, "Delete")));
  return node;
}

function threadBlock(thread) {
  const box = thread.can_reply
    ? replyBox(thread.id, "", reloadComments, openComments?.account)
    : el("div", { class: "muted" }, "Replies are closed on this thread.");
  const replies = thread.replies.map((r) => {
    const node = ownActions(r, commentBlock(r));
    if (!r.mine && thread.can_reply) {
      node.append(el("div", { class: "actions" }, el("button", {
        type: "button",
        onclick: () => {
          const area = box.querySelector("textarea");
          const mention = r.author.startsWith("@") ? r.author : `@${r.author}`;
          if (!area.value.startsWith(mention)) area.value = `${mention} ${area.value}`;
          area.dispatchEvent(new Event("input"));
          area.focus();
        },
      }, "Reply")));
    }
    return node;
  });
  return el("article", {},
    el("span", { class: `badge ${thread.answered ? "public" : "draft"}` }, thread.answered ? "answered" : "to answer"),
    ownActions(thread.comment, commentBlock(thread.comment)),
    el("div", { class: "replies" }, replies),
    box);
}

async function reloadComments() {
  const current = openComments;
  if (!current) return;
  const result = await api(`/api/youtube/videos/${encodeURIComponent(current.videoId)}/comments`, undefined, { youtube: current.account });
  if (openComments !== current) return; // the dialog moved on while loading
  const target = current.into || $("dbody"); // in the panel of the table, or in the dialog
  const content = [
    current.into ? null : el("div", { class: "actions" }, el("button", { type: "button", onclick: (e) => guard(e.currentTarget, reloadComments) }, "Reload"),
      el("span", { class: "muted" }, `${result.threads.length} thread(s), read at ${new Date().toLocaleTimeString(LOCALE)}`),
      link(`https://www.youtube.com/watch?v=${encodeURIComponent(current.videoId)}`, "Open on YouTube")),
    ...result.threads.map(threadBlock),
  ];
  if (!result.threads.length) content.push(el("p", { class: "muted" }, "No comment on this video."));
  if (result.truncated) content.push(el("p", { class: "muted" }, "Only the 1000 latest threads are shown."));
  target.replaceChildren(...content.filter(Boolean));
  await load("cached"); // pending counters
}

function openDialog(title, ...content) {
  playing = null; // back to the normal size
  perf = null;
  $("dialog").classList.remove("playerbox", "perfbox", "infobox");
  if ($("dialog").dataset.next) { $("dialog").classList.add($("dialog").dataset.next); delete $("dialog").dataset.next; } // set by the caller for this opening only
  $("dialog").style.width = "";
  $("dtitle").textContent = translate(title);
  $("dbody").replaceChildren(...content.filter(Boolean));
  if (!$("dialog").open) $("dialog").showModal();
}

function showComments(videoId, title, account) {
  openComments = { videoId, account: account ?? owner.get(`youtube:${videoId}`) };
  openDialog(`Comments — ${title}`, el("p", { class: "muted" }, "Loading…"));
  reloadComments().catch((e) => {
    $("dbody").replaceChildren(el("div", { class: "warn" }, e.message));
  });
}

function tiktokComments(p) {
  openComments = null;
  openDialog("TikTok comments",
    el("p", {}, `This video has ${num(p.comments)} comment(s). TikTok's public API gives their number only: they cannot be listed or answered from here.`),
    el("p", {}, link(p.url, "Open the video on TikTok") || "Open the TikTok app to read them."));
}

// ----------------------------------------------------------------------- edits
function field(label, control, hint) {
  return el("label", {}, el("span", {}, label), control, hint ? el("span", { class: "muted" }, hint) : null);
}

function select(options, value) {
  return el("select", {}, options.map(([v, text]) => el("option", { value: v, selected: v === value }, text)));
}

const VISIBILITY = [["public", "Public"], ["unlisted", "Unlisted (link only)"], ["private", "Private"]];

async function editVideo(id) {
  const scope = scopeFor("youtube", id);
  const v = await api(`/api/youtube/videos/${encodeURIComponent(id)}`, undefined, scope);
  openComments = null;
  const title = el("input", { type: "text", maxlength: 100, value: v.title });
  const description = el("textarea", { rows: 8, maxlength: 5000 });
  description.value = v.description;
  const privacy = select(VISIBILITY, v.privacy);
  const save = el("button", { type: "submit", class: "primary" }, "Save on YouTube");
  const form = el("form", {},
    field("Title", title), field("Description", description),
    field("Visibility", privacy, v.publish_at ? `Scheduled release on ${when(v.publish_at)}: changing the visibility cancels it.` : null),
    save);
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    if (privacy.value !== v.privacy && !window.confirm(translate(`Change the visibility from "${v.privacy}" to "${privacy.value}" on YouTube?`))) return;
    guard(save, async () => {
      const changes = {};
      if (title.value !== v.title) changes.title = title.value;
      if (description.value !== v.description) changes.description = description.value;
      if (privacy.value !== v.privacy) changes.privacy = privacy.value;
      await api(`/api/youtube/videos/${encodeURIComponent(id)}`, changes, scope);
      $("dialog").close();
      toast("Saved on YouTube.");
      await load("cached");
    });
  });
  openDialog("Edit the YouTube video", form);
}

async function editProject(folder) {
  const path = `/api/projects/${encodeURIComponent(folder)}`;
  const p = await api(path);
  openComments = null;
  const title = el("input", { type: "text", maxlength: 100, value: p.title });
  const description = el("textarea", { rows: 5, maxlength: 5000 });
  description.value = p.description;
  const caption = el("textarea", { rows: 3, maxlength: 2200 });
  caption.value = p.caption;
  const hashtags = el("input", { type: "text", value: p.hashtags.join(" ") });
  const schedule = el("input", { type: "datetime-local", value: (p.schedule || "").slice(0, 16) });
  const scheduleBefore = schedule.value;
  const privacy = select(VISIBILITY, p.youtube_privacy);
  const save = el("button", { type: "submit", class: "primary" }, "Save");
  const form = el("form", {},
    p.published.length ? el("div", { class: "warn" }, `Already published on ${p.published.map((x) => NAMES[x] || x).join(", ")}: these changes do not modify what is online there.`) : null,
    field("Publication time", schedule, `Server time (${data.timezone}). Empty: nothing is published automatically.`),
    field("YouTube visibility", privacy), field("Title", title), field("YouTube description", description),
    field("Caption (TikTok)", caption), field("Hashtags", hashtags, "Separated by spaces."),
    save);
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const changes = {
      title: title.value, description: description.value, caption: caption.value,
      hashtags: hashtags.value, youtube_privacy: privacy.value,
    };
    // sent only when changed: the field cannot represent a time zone written in publish.json
    if (schedule.value !== scheduleBefore) changes.schedule = schedule.value;
    guard(save, async () => {
      try {
        await api(path, changes);
      } catch (error) {
        if (!error.confirm || !window.confirm(`${translate(error.message)}\n\n${translate("Continue?")}`)) throw error;
        await api(path, { ...changes, confirm_past: true });
      }
      $("dialog").close();
      toast("Saved on the server.");
      await load("cached");
    });
  });
  openDialog(`Planned publication — ${folder}`, form);
}

// ------------------------------------------------------------ watch statistics
const percent = (ratio) => (ratio === null || ratio === undefined ? "—" : `${Math.round(ratio * 100)} %`);
const duration = (seconds) => (seconds === null || seconds === undefined ? "—"
  : seconds < 60 ? `${Math.round(seconds)} s`
    : seconds < 3600 ? `${Math.floor(Math.round(seconds) / 60)} min ${Math.round(seconds) % 60} s`
      : `${Math.floor(Math.round(seconds / 60) / 60)} h ${Math.round(seconds / 60) % 60} min`);

function watchSummary(p) {
  if (p.platform !== "youtube" || !watch?.available) return null;
  const w = watch.videos[p.id];
  if (!w) return null; // a few days behind: the details of the video say so
  return el("span", { class: "watch" },
    el("strong", {}, percent(w.averageViewPercentage / 100)), " watched on average",
    w.endRatio === null || w.endRatio === undefined ? null : [" · ", el("strong", {}, percent(w.endRatio)), " still there at the end"]);
}

function svgNode(name, attrs, text) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", name);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  if (text !== undefined) node.textContent = translate(text);
  return node;
}

function table(headers, rows) {
  return el("table", {}, el("thead", {}, el("tr", {}, headers.map((t, i) => el("th", { class: i ? "num" : "" }, t)))),
    el("tbody", {}, rows.map((cells) => el("tr", {}, cells.map((c, i) => el("td", { class: i ? "num" : "" }, c))))));
}

const SOURCES = {
  SHORTS: "Shorts feed", YT_SEARCH: "YouTube search", SUBSCRIBER: "Home and subscriptions", YT_CHANNEL: "Channel page",
  EXT_URL: "External sites", RELATED_VIDEO: "Suggested videos", NO_LINK_OTHER: "Direct or unknown",
  PLAYLIST: "Playlists", YT_OTHER_PAGE: "Other YouTube pages", NOTIFICATION: "Notifications", HASHTAGS: "Hashtag pages",
};

// ------------------------------------------------------------------ video info
function copyField(label, text, rows, hint) {
  const area = el("textarea", { rows, readonly: true, "aria-label": label });
  area.value = text;
  return el("div", { class: "copyfield" },
    el("div", { class: "chead" }, el("strong", {}, label), hint ? el("span", { class: "muted" }, hint) : null,
      el("button", { type: "button", disabled: !text, onclick: (e) => guard(e.currentTarget, () => copy(text, label)) }, "Copy")),
    area);
}

// One platform at a time, YouTube first; the name of the other tabs says how they compare with it.
function comparison(p) {
  if (!p.differs) return ["", "Reference"];
  const { text, hashtags } = p.differs;
  if (text && hashtags) return ["differs", "≠ Text and hashtags"];
  if (text) return ["differs", "≠ Text differs"];
  if (hashtags) return ["differs", "≠ Hashtags differ"];
  return ["same", "= Same as YouTube"];
}

// words, punctuation marks and the spaces between them
const tokens = (text) => text.match(/\s+|[.,!?:;]|[^\s.,!?:;]+/g) || [];

// the text of a platform, with what YouTube does not have marked; also what only YouTube has
function compareTexts(p, youtube) {
  const own = tokens(p.text), reference = tokens(youtube.text);
  const count = (list) => list.reduce((map, t) => map.set(t, (map.get(t) || 0) + 1), new Map());
  const mine = count(own), theirs = count(reference);
  const lower = (list) => new Set(list.map((t) => t.toLowerCase()));
  const myTags = lower(p.hashtags), theirTags = lower(youtube.hashtags);
  const isNew = (t) => (p.hashtags.includes(t) ? !theirTags.has(t.toLowerCase()) : mine.get(t) > (theirs.get(t) || 0));
  const words = [...theirs.keys()].filter((t) => t.trim() && !youtube.hashtags.includes(t) && theirs.get(t) > (mine.get(t) || 0));
  return {
    marked: own.map((t) => (t.trim() && isNew(t) ? el("mark", {}, t) : t)),
    missing: [...words, ...youtube.hashtags.filter((t) => !myTags.has(t.toLowerCase()))],
  };
}

function infoField(label, text, buttons, content = raw(text), grow = false) {
  return el("div", { class: grow ? "infofield grow" : "infofield" },
    el("div", { class: "infohead" }, el("strong", {}, label),
      el("span", { class: "actions" }, buttons.map(([name, value, what]) => el("button",
        { type: "button", disabled: !value, onclick: (e) => guard(e.currentTarget, () => copy(value, what)) }, name)))),
    el("div", { class: "infotext" }, content));
}

function platformInfo(p, youtube) {
  if (p === youtube) {
    return [
      infoField("Title", p.title, [["Copy", p.title, "Title"]]),
      infoField("Description", p.text, [["Copy", p.text, "Description"]], undefined, true), // the one that scrolls
      infoField("Tags", p.tags.join(", "), [["Copy", p.tags.join(", "), "Tags"]]),
    ];
  }
  const name = NAMES[p.platform];
  const box = el("div", { class: "grow" });
  const draw = (highlight) => {
    const result = highlight ? compareTexts(p, youtube) : null;
    box.replaceChildren(...[
      infoField("Caption", p.text, [["Copy", p.text, `${name} caption`], ["Text only", p.body, "Text"],
        ["Hashtags only", p.hashtags.join(" "), "Hashtags"]], result ? result.marked.map((x) => (typeof x === "string" ? raw(x) : x)) : raw(p.text), true),
      p.dropped.length ? el("div", { class: "muted" }, `${p.dropped.join(" ")} left out: 5 hashtags at most.`) : null,
      result?.missing.length ? el("div", { class: "muted" }, `On YouTube but not here: ${result.missing.join("   ")}`) : null,
    ].filter(Boolean));
  };
  draw(false);
  const toggle = p.differs.text || p.differs.hashtags
    ? el("label", { class: "infodiff" },
      el("input", { type: "checkbox", onchange: (e) => draw(e.target.checked) }),
      el("span", {}, "Show what differs from YouTube"))
    : null;
  return [box, toggle].filter(Boolean);
}

// the questions to type in YouTube Studio, each text with its own copy button
function quizInfo(quiz) {
  const line = (text, what, ...before) => el("div", { class: "quizline" },
    el("span", {}, ...before, raw(text)),
    el("button", { type: "button", onclick: (e) => guard(e.currentTarget, () => copy(text, what)) }, "Copy"));
  return [
    el("div", { class: "scrollarea" }, ...quiz.questions.map((q, i) => el("div", { class: "infofield" },
      el("div", { class: "infohead" }, el("strong", {}, `Question ${i + 1} · ${q.at}`),
        el("button", { type: "button", onclick: (e) => guard(e.currentTarget, () => copy(q.at, "Duration")) }, "Copy duration")),
      el("div", { class: "infotext" }, line(q.question, `Question ${i + 1}`),
        q.answers.map((a) => line(a.text, "Answer", el("span", { class: a.right ? "quizright" : "quizwrong" },
          a.right ? "✓ " : "○ "))))))),
    quiz.comment ? infoField("Comment to pin", quiz.comment, [["Copy", quiz.comment, "Comment"]]) : null,
  ].filter(Boolean);
}

// each subtitle file: read, copy, download
function subtitleInfo(tracks) {
  const box = el("div", { class: "subtitles" });
  const buttons = tracks.map((track) => el("button", { type: "button", class: "tab", onclick: () => show(track) },
    flag(track.lang), ` ${track.lang}`));
  const show = (track) => {
    buttons.forEach((b, i) => b.setAttribute("aria-pressed", String(tracks[i] === track)));
    buttons.forEach((b, i) => b.classList.toggle("active", tracks[i] === track));
    const area = el("textarea", { rows: 16, class: "code", readonly: true, "aria-label": track.file });
    area.value = track.text;
    box.replaceChildren(el("div", { class: "infohead" }, el("strong", {}, track.file),
      el("span", { class: "actions" },
        el("button", { type: "button", onclick: (e) => guard(e.currentTarget, () => copy(track.text, track.file)) }, "Copy"),
        el("button", { type: "button", onclick: () => download(track.file, track.text) }, "Download"))), area);
  };
  show(tracks[0]);
  return [el("div", { class: "playerbar" }, buttons), box];
}

// The thumbnail YouTube gets at publication (the "thumbnail" file, or the frame at cover_time_ms), to copy by hand
async function copyImage(src) {
  try {
    const bitmap = await createImageBitmap(await (await fetch(src)).blob());
    const canvas = el("canvas", { width: bitmap.width, height: bitmap.height });
    canvas.getContext("2d").drawImage(bitmap, 0, 0);
    const png = await new Promise((done) => canvas.toBlob(done, "image/png"));   // the clipboard takes PNG
    await navigator.clipboard.write([new ClipboardItem({ "image/png": png })]);
    toast("Image copied.");
  } catch { toast("Could not copy the image: use Download."); }
}
function coverInfo(folder) {
  const video = (data?.videos || []).find((v) => v.folder === folder);
  if (!video?.files?.cover) return [];
  const src = mediaUrl(folder, "cover");
  const live = video.platforms.some((r) => r.platform === "youtube" && r.id && EMBEDS.youtube.states.includes(r.state));
  const shows = [el("figure", {}, el("img", { src, alt: translate("Thumbnail"), loading: "lazy" }),
    el("figcaption", { class: "muted" }, "Sent to YouTube at publication"))];
  if (live) shows.push(el("figure", {}, el("img", { src: `https://i.ytimg.com/vi/${encodeURIComponent(video.youtube_id)}/mqdefault.jpg`, alt: "" }),
    el("figcaption", { class: "muted" }, "On YouTube now")));
  return [el("div", { class: "coverbox" }, el("h4", {}, "Thumbnail"), el("div", { class: "covers" }, shows),
    el("div", { class: "actions" },
      el("button", { type: "button", onclick: (e) => guard(e.currentTarget, () => copyImage(src)) }, "Copy image"),
      el("button", { type: "button", onclick: () => el("a", { href: src, download: `${folder}.jpg` }).click() }, "Download")))];
}

async function showInfo(folder, first) {
  const p = await api(`/api/projects/${encodeURIComponent(folder)}`);
  openComments = null;
  const panel = el("div", { role: "tabpanel" });
  // a platform the video is not on has no tab: TikTok only when the video is there (YouTube always comes first)
  const there = (platform) => platform.platform !== "tiktok"
    || (data?.videos || []).some((v) => v.folder === folder && v.platforms.some((r) => r.platform === "tiktok" && r.id));
  const shown = p.platforms.filter(there);
  if (!shown.length) shown.push(p.platforms[0]);
  const tabs = shown.map((platform) => {
    const [state, label] = comparison(platform);
    return el("button", { type: "button", role: "tab", class: platform.platform, onclick: () => select(platform) },
      el("strong", {}, NAMES[platform.platform]), el("small", { class: state }, label));
  });
  const quizTab = p.quiz
    ? el("button", { type: "button", role: "tab", onclick: () => select("quiz") },
      el("strong", {}, "Quiz"), el("small", {}, `${p.quiz.questions.length} questions`))
    : null;
  if (quizTab) tabs.push(quizTab);
  const subTab = p.subtitles?.length
    ? el("button", { type: "button", role: "tab", onclick: () => select("subtitles") },
      el("strong", {}, "Subtitles"), el("small", {}, `${p.subtitles.length} languages`))
    : null;
  if (subTab) tabs.push(subTab);
  const select = (chosen) => {   // a platform, "quiz" or "subtitles"
    const on = chosen === "quiz" ? quizTab : chosen === "subtitles" ? subTab : tabs[shown.indexOf(chosen)];
    tabs.forEach((tab) => tab.setAttribute("aria-selected", String(tab === on)));
    panel.replaceChildren(...(chosen === "quiz" ? quizInfo(p.quiz)
      : chosen === "subtitles" ? subtitleInfo(p.subtitles) : [...platformInfo(chosen, shown[0]),
        ...(chosen.platform === "youtube" ? [...coverInfo(folder), ...relatedInfo(folder)] : [])]));
  };
  select(first === "quiz" && quizTab ? "quiz" : first === "subtitles" && subTab ? "subtitles" : shown[0]);
  $("dialog").dataset.next = "infobox";
  openDialog(`Video info — ${folder}`,
    el("div", { class: "infotabs", role: "tablist", "aria-label": "Platforms" }, tabs),
    panel,
    el("div", { class: "actions infofoot" },
      el("button", { type: "button", onclick: (e) => guard(e.currentTarget, () => editProject(folder)) }, "Edit fields"),
      el("button", { type: "button", onclick: () => editJson(p) }, "View or edit the JSON")));
}

function download(name, text) {
  const url = URL.createObjectURL(new Blob([text], { type: "application/json" }));
  el("a", { href: url, download: name }).click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function editJson(p) {
  openComments = null;
  const area = el("textarea", { rows: 20, class: "code", spellcheck: "false", "aria-label": "publish.json" });
  area.value = p.json;
  const save = el("button", { type: "button", class: "primary" }, "Save publish.json");
  save.addEventListener("click", () => guard(save, async () => {
    const path = `/api/projects/${encodeURIComponent(p.folder)}/json`;
    const body = { json: area.value, version: p.version };
    try {
      await api(path, body);
    } catch (error) {
      if (!error.confirm || !window.confirm(`${translate(error.message)}\n\n${translate("Continue?")}`)) throw error;
      await api(path, { ...body, confirm_past: true });
    }
    toast("Saved on the server.");
    await load("cached");
    await showInfo(p.folder);
  }));
  const published = JSON.stringify(p.published_json, null, 2);
  openDialog(`publish.json — ${p.folder}`,
    el("div", { class: "actions" },
      el("button", { type: "button", onclick: (e) => guard(e.currentTarget, () => showInfo(p.folder)) }, "Back"),
      el("button", { type: "button", onclick: (e) => guard(e.currentTarget, () => copy(area.value, "publish.json")) }, "Copy"),
      el("button", { type: "button", onclick: () => download(`${p.folder}_publish.json`, area.value) }, "Download")),
    p.published.length ? el("div", { class: "warn" }, "Already published: changing this file does not modify what is online.") : null,
    el("div", { class: "replybox" }, area, save),
    copyField("published.json (publication log, read only)", published, 8));
}

// --------------------------------------------------------------------- version
let shownBuild = null; // the build this tab was loaded from

// A tab left open (a phone keeps it for days) gets new figures but keeps the old page: when the
// server runs another build, reload, or only propose it if something is being done on the page.
async function showVersion() {
  const v = await api("/api/version");
  const build = `${v.commit} ${v.built}`;
  if (shownBuild !== null) {
    if (build === shownBuild) return;
    const busy = $("dialog").open || drafts.size || ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName)
      || $("f-text").value || plan.pending.size;
    if (busy) $("update").hidden = false;
    else window.location.reload();
    return;
  }
  shownBuild = build;
  $("version").textContent = translate([
    `video-studio ${v.version || "unknown version"}`,
    v.commit ? `build ${v.commit}${v.built ? ` of ${when(v.built)}` : ""}` : "no build information",
    v.runtime === "docker" ? "running in Docker" : "running in plain Python (no container)",
    `started ${when(v.started)}`,
  ].join(" · "));
}

// ----------------------------------------------------------------------- YouTube quota
// units used today (an estimate: every call of this project is counted, see tools/publish/quota.py)
const QUOTA_USES = { "videos.list": "Reading the videos", "videos.update": "Changing titles, texts and times", "commentThreads.list": "Reading the comments",
  "comments.insert": "Answering comments", "channels.list": "Reading the channels", "captions.insert": "Sending subtitles", "captions.list": "Reading the subtitles",
  "thumbnails.set": "Thumbnails", "playlistItems.list": "Reading the playlists", "search.list": "Searching" };
async function loadQuota() {
  const q = await api("/api/quota");
  const resetAt = new Date(q.resets_at);
  const reset = resetAt.toLocaleTimeString(LOCALE, { hour: "2-digit", minute: "2-digit" });
  const box = $("quota");
  box.hidden = false;
  const out = q.exhausted || q.left <= 0;
  box.classList.toggle("out", out);
  box.classList.toggle("low", !out && q.left < q.limit * 0.2);
  $("quota-text").textContent = out ? translate("YouTube quota used up") : `${num(q.left)} ${translate("units available")}`;
  $("quota-reset").textContent = `${translate("reset")} ${reset}`;
  $("quota-fill").style.width = `${Math.max(0, Math.min(100, (q.left / q.limit) * 100))}%`;
  const minutes = Math.max(0, Math.round((resetAt - Date.now()) / 60000));
  const rows = q.main.map(([m, n]) => el("div", { class: "qrow" }, el("span", {}, translate(QUOTA_USES[m.replace("youtube.", "")] || m.replace("youtube.", ""))), el("span", {}, num(n))));
  $("quota-panel").replaceChildren(
    el("div", { class: "qrow head" }, el("strong", {}, "YouTube quota of the day (estimated by video-studio)"),
      el("span", { class: "muted" }, `${translate("starts again in")} ${Math.floor(minutes / 60)} h ${String(minutes % 60).padStart(2, "0")}`)),
    ...rows,
    el("div", { class: "qrow foot" }, el("span", {}, "Video uploads (separate counter)"), el("span", {}, "—")));
}
$("quota-btn").addEventListener("click", () => {
  const open = $("quota-panel").hidden;
  $("quota-panel").hidden = !open;
  $("quota-btn").setAttribute("aria-expanded", String(open));
});
setInterval(() => { if (!document.hidden) loadQuota().catch(() => {}); }, 60000);

// ----------------------------------------------------------------------- start
const PAGE_TITLES = { videos: "Videos", pending: "Comments", next: "Next video", planning: "Planning", related: "Related videos" };
const TAB_PATH = { videos: "/videos", pending: "/comments", next: "/next", planning: "/planning", related: "/related" };
const tabOfPath = (path) => Object.keys(TAB_PATH).find((t) => TAB_PATH[t] === path.replace(/\/+$/, ""));
function showTab(name, { push = true } = {}) {
  for (const tab of ["videos", "pending", "next", "planning", "related"]) {
    $(tab).hidden = tab !== name;
    $(`tab-${tab}`).classList.toggle("active", tab === name);
  }
  document.body.classList.toggle("planning", name === "planning"); // full width, no tiles (style.css)
  $("page-title").textContent = translate(PAGE_TITLES[name]);
  if (name !== "planning") closeSheet();
  // each page has its own address (/planning?youtube=Channel): bookmark, back button, link to share
  const url = new URL(window.location.href);
  url.hash = "";
  const here = tabOfPath(url.pathname);
  if (here && here !== name) {
    for (const key of [...url.searchParams.keys()]) if (!PLATFORMS.includes(key)) url.searchParams.delete(key); // filters belong to the list
  }
  url.pathname = TAB_PATH[name];
  try {
    if (push && url.href !== window.location.href && here !== name) window.history.pushState({ tab: name }, "", url);
    else window.history.replaceState({ tab: name }, "", url);
  } catch { /* too many changes at once */ }
  if (name === "videos") writeFilterUrl();
  document.dispatchEvent(new CustomEvent("tabshown", { detail: name }));
}
// back / forward between the pages
window.addEventListener("popstate", () => {
  const name = tabOfPath(window.location.pathname) || "videos";
  showTab(name, { push: false });
  if (name === "planning") renderPlanner();
  if (name === "next") { renderNext(); guard(null, loadReports); }
  if (name === "related") renderRelated();
});
$("tab-videos").addEventListener("click", () => showTab("videos"));
$("tab-pending").addEventListener("click", () => { showTab("pending"); guard(null, () => load("auto")); });
$("tab-next").addEventListener("click", () => { showTab("next"); renderNext(); guard(null, loadReports); });
$("tab-planning").addEventListener("click", () => { showTab("planning"); renderPlanner(); guard(null, () => load("auto")); });
$("tab-related").addEventListener("click", () => { showTab("related"); renderRelated(); guard(null, () => load("auto")); });
$("refresh").addEventListener("click", (e) => guard(e.currentTarget, async () => {
  await load("force");
  toast("Counters refreshed.");
}));
$("dclose").addEventListener("click", () => $("dialog").close());
$("dialog").addEventListener("close", () => {
  if ($("dialog").open) return; // reopened meanwhile
  openComments = null;
  playing = null;
  perf = null;
  $("dbody").replaceChildren(); // stops a video being played
});

document.body.append(tipBox);
tipBox.addEventListener("pointerenter", () => clearTimeout(tipTimer));
tipBox.addEventListener("pointerleave", (e) => { if (e.pointerType === "mouse") hideSoon(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") hideTip(); });
document.addEventListener("pointerdown", (e) => { if (tip && !tipBox.contains(e.target) && !tip.anchor.contains(e.target)) hideTip(); });
window.addEventListener("resize", () => { if (tip) placeTip(); });

let saved = addressFilters();
if (!saved) try { saved = JSON.parse(localStorage.getItem("vs-filters")); } catch { /* no storage */ }
applyFilters(saved);
for (const id of Object.keys(FILTERS)) $(id).addEventListener("change", () => { saveFilters(); renderList(); });
$("f-group").checked = groupSetting();
$("f-group").addEventListener("change", () => {
  try { localStorage.setItem("vs-group", $("f-group").checked ? "1" : "0"); } catch { /* private window */ }
  renderList();
});
$("f-deleted").checked = showDeleted;
$("f-deleted").addEventListener("change", () => setShowDeleted($("f-deleted").checked));
$("f-channel").addEventListener("change", () => { writeFilterUrl(); renderList(); });
$("f-text").addEventListener("input", () => { writeFilterUrl(); renderList(); });
$("f-toggle").addEventListener("click", () => {
  const open = $("f-panel").classList.toggle("open");
  $("f-toggle").setAttribute("aria-expanded", String(open));
});
$("f-reset").addEventListener("click", () => { $("f-text").value = ""; $("f-channel").value = "all"; applyFilters(null); saveFilters(); renderList(); });

// live: comments every minute while their dialog is open, counters every 5 minutes
setInterval(() => {
  const typing = ["TEXTAREA", "INPUT"].includes(document.activeElement?.tagName);
  if (document.hidden || typing || !openComments) return;
  if ($("dbody").querySelector(".replybox textarea:not([data-thread])")) return; // own comment being edited
  reloadComments().catch(() => {});
}, 60000);
document.addEventListener("visibilitychange", () => { // back on the tab: new page? new figures?
  if (document.hidden) return;
  showVersion().then(() => ($("dialog").open ? null : load("auto"))).catch(() => {});
});
$("reload").addEventListener("click", () => window.location.reload());
setInterval(() => {
  if (!document.hidden) showVersion().catch(() => {});
  if (!document.hidden && !$("dialog").open) load("auto").then(loadWatch).then(loadReports).catch(() => {});
}, 300000);

function start() {
  return guard(null, async () => {
    await load("cached"); // immediate display of the last known values…
    loadReports().catch(() => {}); // …with the verdicts from the last reading of YouTube Analytics…
    await load("auto"); // …then fresh ones
    await loadWatch();
    await loadReports();
  });
}

initPlanner();
{ // the first page: from the address (/planning), or an old link (#planning, or the bare address)
  const first = window.location.hash === "#planning" ? "planning" : tabOfPath(window.location.pathname) || "videos";
  showTab(first, { push: false });
  if (first === "planning") renderPlanner();
  if (first === "next") renderNext();
  if (first === "related") renderRelated();
}
guard(null, showVersion);
loadQuota().catch(() => {});
guard(null, initAccounts).then(start);
