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
    else if (key === "value") node.value = value;
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

const num = (n) => (n === null || n === undefined ? "—" : n.toLocaleString("en-GB"));
const when = (iso) => {
  const d = new Date(iso);
  if (!iso || Number.isNaN(d.getTime())) return "";
  return d.toLocaleString("en-GB", iso.length === 10 ? { dateStyle: "medium" } : { dateStyle: "medium", timeStyle: "short" });
};
const delta = (n) => (n ? el("span", { class: n > 0 ? "delta" : "delta neg" }, ` ${n > 0 ? "+" : ""}${num(n)}`) : null);
const safeUrl = (url) => (typeof url === "string" && url.startsWith("https://") ? url : null);
const link = (url, label) => (safeUrl(url) ? el("a", { href: url, target: "_blank", rel: "noopener" }, label) : null);

// a label with a shorter form for phones (style.css shows one of the two)
const both = (wide, narrow) => [el("span", { class: "wide" }, wide), el("span", { class: "narrow" }, narrow)];

function toast(message, bad = false) {
  const box = $("toast");
  // a modal dialog covers the page: the message must be inside it to be seen
  ($("dialog").open ? $("dialog") : document.body).append(box);
  box.textContent = message;
  box.className = bad ? "bad" : "";
  box.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { box.hidden = true; }, bad ? 9000 : 3500);
}

// ------------------------------------------------------------------------- API
async function api(path, body) {
  const options = { redirect: "manual", headers: {} };
  if (body !== undefined) {
    options.method = "POST";
    options.headers = { "Content-Type": "application/json", "X-VS-Request": "1" };
    options.body = JSON.stringify(body);
  }
  const res = await fetch(path, options);
  if (res.type === "opaqueredirect" || res.status === 401) {
    // sign-in expired: a full page load goes through the login page again (typed replies are lost)
    if (!drafts.size || window.confirm("Your session has expired. Sign in again? Unsent replies will be lost.")) {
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
  if (button) button.disabled = true;
  try {
    await action();
  } catch (e) {
    toast(e.message, true);
  } finally {
    if (button) button.disabled = false;
  }
}

async function load(refresh) {
  data = await api(`/api/dashboard?refresh=${refresh}`);
  render();
}

async function loadWatch() {
  watch = await api("/api/youtube/analytics");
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

function tile(label, value, ...sub) {
  return el("div", { class: "tile" }, el("div", { class: "label" }, label),
    el("div", { class: "value" }, value), el("div", { class: "muted" }, ...sub));
}

// counter of the top of the page: on phones the small ones only keep their 24-hour change
function counter(label, value, base, change) {
  return tile(label, value, el("span", { class: "base" }, base),
    change ? el("span", { class: "change" }, el("span", { class: "base" }, " · "), delta(change), " in\u00a024\u00a0h") : null);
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

let audience = null; // YouTube audience, read when first asked for
let audienceAsked = 0;

function withAudience(content) {
  if (Date.now() - audienceAsked > 600000 || (audience && !audience.available && Date.now() - audienceAsked > 60000)) {
    audienceAsked = Date.now();
    api("/api/youtube/audience").then((result) => { audience = result; if (tip) fillTip(); })
      .catch((e) => { audience = { available: false, reason: e.message }; if (tip) fillTip(); });
  }
  if (!audience) return el("p", { class: "muted" }, "Loading…");
  if (!audience.available) return el("p", { class: "muted" }, audience.reason);
  return [content(audience), el("p", { class: "muted" },
    audience.until ? `YouTube Analytics, data up to ${when(audience.until)}.` : "YouTube Analytics has no data yet.")];
}

const heading = (text) => el("h4", {}, text);
const nothing = (text) => el("p", { class: "muted" }, text);
const countryName = (code) => (/^[A-Z]{2}$/.test(code) ? new Intl.DisplayNames(["en"], { type: "region" }).of(code) : code);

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

function subscriberDetails() {
  return [tipHead("Subscribers", "YouTube channel", "youtube"), withAudience((a) => [
    heading("Gained and lost"),
    a.changes.length ? table(["Day", "Gained", "Lost"],
      a.changes.map((d) => [when(d.day), num(d.subscribersGained), num(d.subscribersLost)])) : nothing("No change recorded yet."),
    heading("Videos that brought subscribers"),
    a.videos === null ? nothing("Not available.") : a.videos.length
      ? table(["Video", "Gained"], a.videos.map((v) => [v.title, num(v.gained)])) : nothing("None from a video's watch page."),
    heading("Who"),
    a.names === null ? nothing("Not available.") : a.names.length ? el("p", {}, a.names.join(", "))
      : nothing("YouTube only names the subscribers whose subscriptions are public: none of yours."),
  ])];
}

function viewerDetails() {
  return [tipHead("Who watches", "YouTube channel", "youtube"), withAudience((a) => [
    heading("Age and gender of viewers"), ageBars(a.viewers),
    heading("Countries, in views"),
    a.countries?.length ? countryBars(a.countries) : nothing("No data yet."),
  ])];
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

// ------------------------------------------------------- details of one video
const videoStats = new Map(); // YouTube watch statistics per video, read when first asked for

function engagement(p) {
  return p.views ? `${(((p.likes || 0) + (p.comments || 0) + (p.shares || 0)) / p.views * 100).toFixed(1)} %` : "—";
}

function pace(p) {
  const hours = p.published ? Math.max((Date.now() - new Date(p.published).getTime()) / 3600000, 1) : null;
  if (!hours) return null;
  return hours < 48 ? ["Views per hour so far", num(Math.round(p.views / hours))]
    : ["Views per day so far", num(Math.round(p.views / (hours / 24)))];
}

function figures(p) {
  return [
    keys([["Views", num(p.views), p.delta24 ? `${p.delta24 > 0 ? "+" : ""}${num(p.delta24)} in 24 h` : null],
      ["Likes", num(p.likes)], ["Engagement", engagement(p)]]),
    table(["", ""], [
      ["Comments", num(p.comments)],
      p.shares === null || p.shares === undefined ? null : ["Shares", num(p.shares)],
      p.duration ? ["Length", duration(p.duration)] : null,
      pace(p),
    ].filter(Boolean)),
  ];
}

function watchDetails(p) {
  let known = videoStats.get(p.id);
  if (!known || Date.now() - known.at > (known.result?.available === false ? 60000 : 600000)) {
    known = { at: Date.now(), result: known?.result };
    videoStats.set(p.id, known);
    const store = (result) => { videoStats.set(p.id, { at: Date.now(), result }); if (tip) fillTip(); };
    api(`/api/youtube/videos/${encodeURIComponent(p.id)}/analytics`).then(store)
      .catch((e) => store({ available: false, reason: e.message }));
  }
  const s = known.result;
  if (!s) return nothing("Loading…");
  if (!s.available) return nothing(s.reason);
  const m = s.summary;
  if (!m) return nothing("No watch statistics for this video yet: YouTube Analytics is a few days behind.");
  return [
    keys([["Watched on average", percent(m.averageViewPercentage / 100), duration(m.averageViewDuration)],
      ["Still there at the end", percent(s.endRatio)], ["Watch time", duration(m.estimatedMinutesWatched * 60)]]),
    table(["", ""], [["Engaged views", num(m.engagedViews)], ["Subscribers gained", num(m.subscribersGained)],
      ["Shares", num(m.shares)]]),
    heading("Age and gender of viewers"), ageBars(s.viewers),
    s.countries.length ? [heading("Countries, in views"), countryBars(s.countries.slice(0, 5))] : null,
    s.sources.length ? [heading("Where views come from"), bars(s.sources.slice(0, 3)
      .map((r) => [SOURCES[r.insightTrafficSourceType] || r.insightTrafficSourceType, r.views, num(r.views)]))] : null,
    s.retention.length ? [heading("Audience retention"), retentionChart(s.retention, 360, 150)] : null,
  ];
}

function videoDetails(video, p) {
  return [
    tipHead(video.title, `${NAMES[p.platform]} · published ${when(p.published) || "—"}`, p.platform),
    figures(p),
    p.platform === "youtube" ? [heading("Watching"), watchDetails(p)] : [
      p.trend?.length > 1 ? [heading("Views over time"), sparkline(p.trend)] : null,
      nothing("TikTok's API gives no watch time, completion rate, sources, countries, ages or genders: see TikTok Studio in the app."),
    ],
  ];
}

const hasDetails = (p) => Boolean(p.id) && (p.platform === "youtube" || p.platform === "tiktok");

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
  if (p.platform === "youtube" && p.id) {
    actions.append(
      el("button", { type: "button", onclick: () => showComments(p.id, p.title || video.title) },
        `Comments (${num(p.comments)})`,
        p.pending ? el("span", { class: "count" }, `${p.pending} to answer`) : null),
      el("button", { type: "button", onclick: (e) => guard(e.currentTarget, () => showStats(p.id, p.title || video.title)) }, "Stats"),
      el("button", { type: "button", onclick: (e) => guard(e.currentTarget, () => editVideo(p.id)) }, "Edit"));
  } else if (p.platform === "tiktok" && p.id) {
    actions.append(el("button", { type: "button", class: p.comments ? null : "wide", onclick: () => tiktokComments(p) },
      `Comments (${num(p.comments)})`));
  }
  actions.append(link(p.url, "Open") || "");

  const commands = p.platform === "youtube" && p.id || p.platform === "tiktok" && p.comments;
  return el("div", { class: commands ? "row" : "row light" },
    platformName(video, p),
    el("div", { class: "vis" }, el("span", { class: `badge ${p.state}` }, p.label),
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
    list.push({ name: "file", label: "Server file", url: `/media/${encodeURIComponent(video.folder)}/video` });
  }
  return list;
}

function thumbnail(video) {
  let src = null;
  if (video.youtube_id) src = `https://i.ytimg.com/vi/${encodeURIComponent(video.youtube_id)}/mqdefault.jpg`;
  else if (video.files?.thumbnail) src = `/media/${encodeURIComponent(video.folder)}/thumbnail`;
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
      ? el("button", { type: "button", onclick: (e) => guard(e.currentTarget, () => copy(video.tiktok_caption)) }, both("Copy TikTok caption", "Copy caption")) : null);
  return el("article", {},
    el("div", { class: "vhead" }, thumbnail(video),
      el("div", { class: "grow" },
        el("h3", {}, el("button", { type: "button", class: "title", onclick: () => showPlayer(video) }, video.title)),
        el("div", { class: "muted" }, when(video.date),
          el("span", { class: "wide" }, ` · ${video.folder || "no project folder"}`), note ? ` · ${note}` : null)),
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
    $("player-note").textContent = "TikTok does not play this video here: use “Open on TikTok” or “Server file”.";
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
      poster: video.files.thumbnail ? `/media/${encodeURIComponent(video.folder)}/thumbnail` : null,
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
  upcoming: ["planned", "none", "scheduled"], draft: ["draft"], public: ["public"],
  private: ["private", "unlisted", "restricted"],
};
const total = (rows, pick) => {
  const values = rows.map(pick).filter((v) => v !== null && v !== undefined);
  return values.length ? values.reduce((a, b) => a + b, 0) : null;
};
// value of a video for each sort, over the platforms shown; null goes to the end of the list
const SORTS = {
  delta: { value: (rows) => total(rows, (r) => r.delta24), text: (v) => `${v > 0 ? "+" : ""}${num(v)} views in 24 h` },
  views: { value: (rows) => total(rows, (r) => r.views), text: (v) => `${num(v)} views` },
  engagement: {
    value: (rows) => {
      const seen = rows.filter((r) => r.views > 0);
      return seen.length ? total(seen, (r) => (r.likes || 0) + (r.comments || 0) + (r.shares || 0)) / total(seen, (r) => r.views) : null;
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
const FILTERS = { "f-status": "all", "f-platform": "all", "f-sort": "date", "f-pending": false };

function selection() {
  const status = $("f-status").value, platform = $("f-platform").value, sort = SORTS[$("f-sort").value];
  const words = $("f-text").value.toLowerCase().split(/\s+/).filter(Boolean);
  const list = [];
  for (const video of data.videos) {
    const rows = video.platforms.filter((p) => platform === "all" || p.platform === platform);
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

function renderList() {
  if (!data) return;
  const list = selection();
  const notice = watch && !watch.available ? el("div", { class: "note" }, watch.reason) : null;
  const empty = data.videos.length ? "No video matches these filters." : "No video yet.";
  $("list").replaceChildren(...[notice].filter(Boolean),
    ...(list.length ? list.map(videoCard) : [el("p", { class: "muted" }, empty)]));
  $("f-count").textContent = list.length === data.videos.length ? `${list.length} video(s)` : `${list.length} of ${data.videos.length}`;
  $("f-count").classList.toggle("all", list.length === data.videos.length);
  // after the details of the new lines have taken over: close those whose line is gone
  queueMicrotask(() => { if (tip && !tip.anchor.isConnected) hideTip(); });
  const active = Object.entries(FILTERS)
    .filter(([id, fallback]) => (id === "f-pending" ? $(id).checked : $(id).value) !== fallback).length;
  $("f-toggle").textContent = active ? `Filters (${active})` : "Filters";
}

// the choice is a convenience of this browser: the page works without it
function saveFilters() {
  const values = Object.fromEntries(Object.keys(FILTERS).map((id) => [id, id === "f-pending" ? $(id).checked : $(id).value]));
  try { localStorage.setItem("vs-filters", JSON.stringify(values)); } catch { /* private window */ }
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

function render() {
  $("updated").textContent = data.collected_at ? `Counters of ${when(data.collected_at)}` : "No collection yet";
  $("errors").replaceChildren(...data.errors.map((e) => el("div", { class: "warn" }, e)));
  const tiles = [];
  for (const [platform, t] of Object.entries(data.totals)) {
    const node = counter(`${NAMES[platform]} views`, num(t.views), `${t.videos} video(s) · ${num(t.likes)} likes`, t.delta24);
    node.classList.add("views");
    tiles.push(platform === "youtube" ? detailed(node, "viewers", viewerDetails) : node);
  }
  for (const [platform, a] of Object.entries(data.accounts)) {
    const youtube = platform === "youtube"; // subscribers; no "following" or account likes
    const node = counter(`${NAMES[platform]} ${youtube ? "subscribers" : "followers"}`, num(a.followers),
      youtube ? `${num(a.videos)} public video(s)` : `following ${num(a.following)} · ${num(a.likes)} likes in total`, a.delta24);
    tiles.push(detailed(node, platform, youtube ? subscriberDetails : () => followerDetails(a)));
  }
  tiles.push(counter("Comments to answer", num(data.pending.length), `YouTube · out of ${num(data.comments_total)} collected`));
  if (tip && !tiles.some((t) => t.classList.contains("detailed"))) hideTip();
  $("tiles").replaceChildren(...tiles);
  renderList();
  $("pending-count").textContent = data.pending.length;
  // do not rebuild the list while a reply is being typed there
  if (!$("pending").contains(document.activeElement)) renderPending();
}

function renderPending() {
  const items = data.pending.map((c) => el("article", {},
    el("div", { class: "muted" }, c.video_title),
    commentBlock(c, { likes: c.likes }),
    replyBox(c.id, "", async () => { await load("cached"); renderPending(); }),
    el("div", { class: "actions" },
      el("button", { type: "button", onclick: () => showComments(c.video_id, c.video_title) }, "See the whole thread"),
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
    el("div", { class: "ctext" }, c.text));
}

function replyBox(threadId, prefill, after) {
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
      await api(`/api/youtube/comments/${encodeURIComponent(threadId)}/reply`, { text });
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
      await api(`/api/youtube/comments/${encodeURIComponent(comment.id)}/edit`, { text: area.value });
      toast("Comment updated.");
      await reloadComments();
    }));
    node.replaceChildren(el("div", { class: "replybox" }, area, save,
      el("button", { type: "button", onclick: () => reloadComments().catch((e) => toast(e.message, true)) }, "Cancel")));
    area.focus();
  };
  const remove = (e) => {
    if (!window.confirm(`Delete your comment permanently?\n\n${comment.text}`)) return;
    guard(e.currentTarget, async () => {
      await api(`/api/youtube/comments/${encodeURIComponent(comment.id)}/delete`, {});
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
    ? replyBox(thread.id, "", reloadComments)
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
  const result = await api(`/api/youtube/videos/${encodeURIComponent(current.videoId)}/comments`);
  if (openComments !== current) return; // the dialog moved on while loading
  const content = [
    el("div", { class: "actions" }, el("button", { type: "button", onclick: (e) => guard(e.currentTarget, reloadComments) }, "Reload"),
      el("span", { class: "muted" }, `${result.threads.length} thread(s), read at ${new Date().toLocaleTimeString("en-GB")}`),
      link(`https://www.youtube.com/watch?v=${encodeURIComponent(current.videoId)}`, "Open on YouTube")),
    ...result.threads.map(threadBlock),
  ];
  if (!result.threads.length) content.push(el("p", { class: "muted" }, "No comment on this video."));
  if (result.truncated) content.push(el("p", { class: "muted" }, "Only the 1000 latest threads are shown."));
  $("dbody").replaceChildren(...content);
  await load("cached"); // pending counters
}

function openDialog(title, ...content) {
  playing = null; // back to the normal size
  $("dialog").classList.remove("playerbox");
  $("dialog").style.width = "";
  $("dtitle").textContent = title;
  $("dbody").replaceChildren(...content.filter(Boolean));
  if (!$("dialog").open) $("dialog").showModal();
}

function showComments(videoId, title) {
  openComments = { videoId };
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
  const v = await api(`/api/youtube/videos/${encodeURIComponent(id)}`);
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
    if (privacy.value !== v.privacy && !window.confirm(`Change the visibility from "${v.privacy}" to "${privacy.value}" on YouTube?`)) return;
    guard(save, async () => {
      const changes = {};
      if (title.value !== v.title) changes.title = title.value;
      if (description.value !== v.description) changes.description = description.value;
      if (privacy.value !== v.privacy) changes.privacy = privacy.value;
      await api(`/api/youtube/videos/${encodeURIComponent(id)}`, changes);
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
        if (!error.confirm || !window.confirm(`${error.message}\n\nContinue?`)) throw error;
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
  if (text !== undefined) node.textContent = text;
  return node;
}

function retentionChart(rows, w = 640, h = 220) {
  const left = 46, bottom = 22, top = 8;
  const max = Math.max(1, ...rows.map((r) => r.audienceWatchRatio));
  const x = (r) => left + r * (w - left - 8);
  const y = (v) => top + (1 - v / max) * (h - top - bottom);
  const svg = svgNode("svg", { viewBox: `0 0 ${w} ${h}`, class: "chart", role: "img", "aria-label": "audience retention" });
  for (const v of [0, max / 2, max]) {
    svg.append(svgNode("line", { x1: left, x2: w - 8, y1: y(v), y2: y(v), class: "grid" }),
      svgNode("text", { x: left - 6, y: y(v) + 4, "text-anchor": "end" }, percent(v)));
  }
  for (const [r, label, anchor] of [[0, "start", "start"], [0.5, "middle", "middle"], [1, "end of video", "end"]]) {
    svg.append(svgNode("text", { x: x(r), y: h - 6, "text-anchor": anchor }, label));
  }
  svg.append(svgNode("polyline", {
    class: "line",
    points: rows.map((r) => `${x(r.elapsedVideoTimeRatio).toFixed(1)},${y(r.audienceWatchRatio).toFixed(1)}`).join(" "),
  }));
  for (const r of rows) {
    const dot = svgNode("circle", { cx: x(r.elapsedVideoTimeRatio), cy: y(r.audienceWatchRatio), r: 4, class: "dot" });
    dot.append(svgNode("title", {}, `At ${percent(r.elapsedVideoTimeRatio)} of the video: ${percent(r.audienceWatchRatio)}`));
    svg.append(dot);
  }
  return svg;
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

async function showStats(videoId, title) {
  openComments = null;
  const loading = el("p", { class: "muted" }, "Loading…");
  openDialog(`Watch statistics — ${title}`, loading);
  const s = await api(`/api/youtube/videos/${encodeURIComponent(videoId)}/analytics`);
  if (!loading.isConnected || !$("dialog").open) return; // closed or showing something else by now
  const about = el("p", { class: "muted" },
    "YouTube Analytics, usually a few days behind the live counters. TikTok does not give these figures through the API used here: see TikTok Studio.");
  if (!s.available) {
    $("dbody").replaceChildren(el("div", { class: "warn" }, s.reason), about);
    return;
  }
  const m = s.summary || {};
  const content = [el("div", { class: "tiles" },
    tile("Watched on average", percent(m.averageViewPercentage === undefined ? null : m.averageViewPercentage / 100), duration(m.averageViewDuration)),
    tile("Still there at the end", percent(s.endRatio), "above 100 %: the end is replayed"),
    tile("Watch time", duration(m.estimatedMinutesWatched === undefined ? null : m.estimatedMinutesWatched * 60), `${num(m.views)} views`),
    tile("Engaged views", num(m.engagedViews), "past the first frame"),
    tile("Subscribers gained", num(m.subscribersGained), "from the watch page"),
    tile("Shares", num(m.shares), `${num(m.likes)} likes`))];
  content.push(el("h3", {}, "Audience retention"), s.retention.length ? retentionChart(s.retention)
    : el("p", { class: "muted" }, "No retention curve yet: YouTube needs more views or more time."));
  content.push(el("h3", {}, "Age and gender of viewers"), ageBars(s.viewers));
  if (s.sources.length) {
    content.push(el("h3", {}, "Where views come from"), table(["Source", "Views", "Watch time"],
      s.sources.map((r) => [SOURCES[r.insightTrafficSourceType] || r.insightTrafficSourceType, num(r.views), duration(r.estimatedMinutesWatched * 60)])));
  }
  if (s.countries.length) {
    const names = new Intl.DisplayNames(["en"], { type: "region" });
    content.push(el("h3", {}, "Countries"), table(["Country", "Views", "Watched on average"],
      s.countries.map((r) => [/^[A-Z]{2}$/.test(r.country) ? names.of(r.country) : r.country, num(r.views), percent(r.averageViewPercentage / 100)])));
  }
  $("dbody").replaceChildren(...content, about);
}

// ------------------------------------------------------------------ video info
function copyField(label, text, rows, hint) {
  const area = el("textarea", { rows, readonly: true, "aria-label": label });
  area.value = text;
  return el("div", { class: "copyfield" },
    el("div", { class: "chead" }, el("strong", {}, label), hint ? el("span", { class: "muted" }, hint) : null,
      el("button", { type: "button", disabled: !text, onclick: (e) => guard(e.currentTarget, () => copy(text, label)) }, "Copy")),
    area);
}

async function showInfo(folder) {
  const p = await api(`/api/projects/${encodeURIComponent(folder)}`);
  openComments = null;
  openDialog(`Video info — ${folder}`,
    el("div", { class: "actions" },
      el("button", { type: "button", onclick: (e) => guard(e.currentTarget, () => editProject(folder)) }, "Edit fields"),
      el("button", { type: "button", onclick: () => editJson(p) }, "View or edit the JSON")),
    copyField("TikTok caption", p.tiktok_text, 4,
      p.tiktok_dropped.length ? `ready to paste; left out (5 hashtags at most): ${p.tiktok_dropped.join(" ")}` : "ready to paste, with hashtags"),
    copyField("Title", p.title, 1),
    copyField("Description (YouTube)", p.description, 5),
    copyField("Caption without hashtags", p.caption, 2),
    copyField("Hashtags", p.hashtags.join(" "), 2),
    copyField("Tags (YouTube)", p.youtube_tags.join(", "), 2));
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
      if (!error.confirm || !window.confirm(`${error.message}\n\nContinue?`)) throw error;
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
      || $("f-text").value;
    if (busy) $("update").hidden = false;
    else window.location.reload();
    return;
  }
  shownBuild = build;
  $("version").textContent = [
    `video-studio ${v.version || "unknown version"}`,
    v.commit ? `build ${v.commit}${v.built ? ` of ${when(v.built)}` : ""}` : "no build information",
    v.runtime === "docker" ? "running in Docker" : "running in plain Python (no container)",
    `started ${when(v.started)}`,
  ].join(" · ");
}

// ----------------------------------------------------------------------- start
function showTab(name) {
  for (const tab of ["videos", "pending"]) {
    $(tab).hidden = tab !== name;
    $(`tab-${tab}`).classList.toggle("active", tab === name);
  }
}
$("tab-videos").addEventListener("click", () => showTab("videos"));
$("tab-pending").addEventListener("click", () => { showTab("pending"); guard(null, () => load("auto")); });
$("refresh").addEventListener("click", (e) => guard(e.currentTarget, async () => {
  await load("force");
  toast("Counters refreshed.");
}));
$("dclose").addEventListener("click", () => $("dialog").close());
$("dialog").addEventListener("close", () => {
  if ($("dialog").open) return; // reopened meanwhile
  openComments = null;
  playing = null;
  $("dbody").replaceChildren(); // stops a video being played
});

document.body.append(tipBox);
tipBox.addEventListener("pointerenter", () => clearTimeout(tipTimer));
tipBox.addEventListener("pointerleave", (e) => { if (e.pointerType === "mouse") hideSoon(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") hideTip(); });
document.addEventListener("pointerdown", (e) => { if (tip && !tipBox.contains(e.target) && !tip.anchor.contains(e.target)) hideTip(); });
window.addEventListener("resize", () => { if (tip) placeTip(); });

let saved = null;
try { saved = JSON.parse(localStorage.getItem("vs-filters")); } catch { /* no storage */ }
applyFilters(saved);
for (const id of Object.keys(FILTERS)) $(id).addEventListener("change", () => { saveFilters(); renderList(); });
$("f-text").addEventListener("input", renderList);
$("f-toggle").addEventListener("click", () => {
  const open = $("f-panel").classList.toggle("open");
  $("f-toggle").setAttribute("aria-expanded", String(open));
});
$("f-reset").addEventListener("click", () => { $("f-text").value = ""; applyFilters(null); saveFilters(); renderList(); });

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
  if (!document.hidden && !$("dialog").open) load("auto").then(loadWatch).catch(() => {});
}, 300000);

guard(null, showVersion);
guard(null, async () => {
  await load("cached"); // immediate display of the last known values…
  await load("auto"); // …then fresh ones
  await loadWatch();
});
