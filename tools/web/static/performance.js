"use strict";
// "Performance" window of a video, its hover summary and the "Next video" tab.
// Figures and verdicts come from the server (tools/stats/diagnose.py): this file only shows them.
// Loaded before app.js, whose helpers it uses once the page runs.

let reports = null; // /api/reports: { videos, brief, markdown, rules }
let reportsError = null;
let perf = null; // { platform, id, editing, folds } while the window of a video is open
const details = new Map(); // views gained in each of the last 24 hours (collected every 15 minutes for a video under 3 days old)
function hourlyChart(values) {
  const w = phone.matches ? 360 : 832, h = 120, left = 34, top = 8, bottom = 22;
  const largest = Math.max(...values.map((v) => v || 0), 1);
  const slot = (w - left) / values.length;
  const svg = svgNode("svg", { viewBox: `0 0 ${w} ${h}`, class: "chart hours", role: "img", "aria-label": "views per hour" });
  svg.append(svgNode("line", { x1: left, x2: w, y1: h - bottom, y2: h - bottom, class: "grid" }),
    svgNode("text", { x: left - 5, y: top + 8, "text-anchor": "end" }, num(largest)),
    svgNode("text", { x: left - 5, y: h - bottom, "text-anchor": "end" }, "0"),
    svgNode("text", { x: left, y: h - 6 }, `${values.length} h ago`),
    svgNode("text", { x: w, y: h - 6, "text-anchor": "end" }, "now"));
  values.forEach((v, i) => {
    if (v === null) return;
    const height = Math.max(v / largest * (h - top - bottom), v ? 1 : 0);
    const bar = svgNode("rect", { x: left + i * slot + 1, y: h - bottom - height, width: Math.max(slot - 2, 1), height, class: "hbar" });
    bar.append(svgNode("title", {}, `${values.length - i} h ago: +${num(v)} views`));
    svg.append(bar);
  });
  return svg;
}

const hours = (p) => (p.hourly?.length ? [heading("Views per hour, last 24 h"), hourlyChart(p.hourly)] : null);

// YouTube curve, sources, countries and audience per video

const PILLARS = { hook: "Hook", retention: "Retention", spread: "Spread" };
const ORDER = { youtube: ["hook", "retention", "spread"], tiktok: ["spread", "hook", "retention"] };
const FIGURES = {
  hook3: { label: "Still watching at 3 s", percent: true }, hook2: { label: "Still watching at 2 s", percent: true },
  stayed: { label: "Stayed to watch", percent: true }, watched: { label: "Watched on average", percent: true },
  end: { label: "At the end", percent: true }, full: { label: "Watched in full", percent: true },
  shares: { label: "Shares per 1,000 views" }, saves: { label: "Saves /1,000" },
  comments: { label: "Comments /1,000" }, likes: { label: "Likes /1,000" },
};
const STUDIO = {
  tiktok: [["avgWatchSeconds", "Average watch time (s)"], ["fullWatched", "Watched in full (%)"],
    ["stillAt2s", "Still there at 2 s (%)"], ["favourites", "Favourites (count)"]],
};
const SYMBOLS = { good: "▲", average: "=", weak: "▼" };

async function loadReports() {
  const mine = generation;
  try {
    // one answer per channel shown; the verdicts of a video are looked up by platform and id
    const answers = await Promise.all(channels().map(async (c) =>
      ({ c, r: await api(`/api/reports?only=${c.platform}`, undefined, { [c.platform]: c.account }) })));
    if (mine !== generation) return;
    reports = answers.length ? { ...answers[0].r, videos: {} } : null;
    for (const { c, r } of answers) {
      for (const [key, report] of Object.entries(r.videos)) reports.videos[key] = { ...report, account: c.account };
    }
    reportsError = null;
  } catch (e) {
    reportsError = e.message;
    throw e;
  } finally {
    if (data) renderList();
    renderNext();
    if (tip) fillTip();
    if (perf && !perf.editing) renderPerf();
  }
}

const reportOf = (platform, id) => reports?.videos?.[`${platform}:${id}`];

function figure(name, value) {
  if (value === null || value === undefined) return "—";
  if (FIGURES[name].percent) return percent(value);
  return value < 10 ? value.toFixed(1) : num(Math.round(value));
}

// word and symbol, so that the verdict does not depend on the colour
function grade(metric, enough = true) {
  if (!metric) return null;
  if (!metric.status) return enough ? null : el("span", { class: "grade none" }, "too early");
  const word = { good: "Strong", average: metric.basis === "median" ? "Typical" : "Average", weak: "Weak" }[metric.status];
  return el("span", { class: `grade ${metric.status}` }, `${SYMBOLS[metric.status]} ${word}`);
}

const symbol = (metric) => (metric?.status ? el("span", { class: `mark-${metric.status}` }, ` ${SYMBOLS[metric.status]}`) : null);

function versus(name, metric) {
  if (metric.basis === "median") {
    const gap = FIGURES[name].percent ? `${Math.round((metric.value - metric.ref) * 100)} pts`
      : metric.ref ? `${Math.round((metric.value / metric.ref - 1) * 100)} %` : "";
    return `Your median ${figure(name, metric.ref)} (mark)${gap ? ` · ${gap.startsWith("-") ? gap.replace("-", "−") : `+${gap}`}` : ""}`;
  }
  if (metric.basis === "threshold") {
    return `Default thresholds: good from ${figure(name, metric.good)}, weak under ${figure(name, metric.weak)}`;
  }
  return null;
}

function meter(name, metric) {
  const scale = Math.max(FIGURES[name].percent ? 1.2 : 10, metric.value * 1.1, (metric.ref || 0) * 1.1);
  const fill = el("span", { class: `fill ${metric.status || "none"}` });
  fill.style.width = `${Math.min(metric.value / scale * 100, 100)}%`; // set by script: allowed by the page policy
  let mark = null;
  if (metric.basis === "median") {
    mark = el("span", { class: "mark" });
    mark.style.left = `${metric.ref / scale * 100}%`;
  }
  return el("div", { class: "meter", role: "img", "aria-label": `${FIGURES[name].label}: ${figure(name, metric.value)}` }, fill, mark);
}

const line = (label, ...value) => el("div", { class: "pline" }, el("span", {}, label), el("span", {}, ...value));

// ------------------------------------------------------------------ the pillars
function missingText(report, pillar) {
  if (report.waiting) {
    return watch && !watch.available ? watch.reason : "Waiting for YouTube Analytics (usually 2 to 3 days behind).";
  }
  if (report.platform === "tiktok" && pillar !== "spread") return "TikTok's API does not give this figure. Copy it from TikTok Studio.";
  if (pillar === "hook") return "No retention curve yet: YouTube needs more views or more time.";
  return "Not available.";
}

function subLines(report, pillar, primary) {
  const m = report.metrics, w = report.watch, tiktok = report.platform === "tiktok";
  const rated = (name, label = FIGURES[name].label) => (m[name]
    ? line([label, m[name].count === undefined ? null : el("span", { class: "muted" }, ` (${num(m[name].count)})`)],
      el("strong", {}, figure(name, m[name].value)), symbol(m[name])) : null);
  if (pillar === "hook") {
    return [primary === "stayed" ? null : rated("stayed")];
  }
  if (pillar === "retention") {
    const relative = w.relative === null || w.relative === undefined ? null
      : w.relative > 0.55 ? "Above typical" : w.relative < 0.45 ? "Below typical" : "Typical";
    return [rated("end"), rated("full"),
      w.watchSeconds === null || w.watchSeconds === undefined ? null : line("Watch time", el("strong", {}, duration(w.watchSeconds))),
      w.engaged === null || w.engaged === undefined ? null
        : line("Engaged views", el("strong", {}, num(w.engaged)), report.base_views ? el("span", { class: "muted" }, ` (${percent(w.engaged / report.base_views)})`) : null),
      relative ? line("Against similar lengths", el("strong", {}, relative)) : null];
  }
  return [
    rated("saves", tiktok ? "Favourites /1,000" : "Saves /1,000"),
    tiktok && !m.saves ? line("Favourites /1,000", el("span", { class: "muted" }, "not entered")) : null,
    rated("comments"),
    w.subscribers === null || w.subscribers === undefined ? null : line("Subscribers gained", el("strong", {}, num(w.subscribers))),
    m.likes ? el("div", { class: "pline muted" }, el("span", {}, `Likes /1,000 (${num(m.likes.count)})`),
      el("span", {}, figure("likes", m.likes.value), symbol(m.likes))) : null,
  ];
}

function pillarCard(report, pillar, index) {
  const name = report.pillars[pillar];
  const metric = name ? report.metrics[name] : null;
  let label = name ? FIGURES[name].label : { hook: report.platform === "tiktok" ? "Still watching at 2 s" : "Still watching at 3 s",
    retention: "Watched on average", spread: "Shares per 1,000 views" }[pillar];
  if (name === "watched" && report.watch.avgSeconds !== null && report.watch.avgSeconds !== undefined) {
    label += ` · ${report.watch.avgSeconds} s${report.duration ? ` of ${report.duration} s` : ""}`;
  }
  if (name === "shares") label += ` · ${num(metric.count)} share(s)`;
  return el("section", { class: "pillar" },
    el("div", { class: "phead" }, el("h3", {}, `${index + 1} · ${PILLARS[pillar]}`), grade(metric, report.enough || report.waiting)),
    el("div", { class: "muted" }, label),
    el("div", { class: metric ? "pvalue" : "pvalue muted" }, metric ? figure(name, metric.value) : "—"),
    metric ? [meter(name, metric), versus(name, metric) ? el("div", { class: "muted" }, versus(name, metric)) : null]
      : el("div", { class: "muted" }, missingText(report, pillar)),
    el("div", { class: "plines" }, subLines(report, pillar, name)));
}

// ------------------------------------------------- figures typed from the Studios
function studioForm(report) {
  const fields = STUDIO[report.platform];
  const inputs = fields.map(([key]) => el("input", { type: "text", inputmode: key === "favourites" ? "numeric" : "decimal",
    name: key, value: report.studio[key]?.value ?? "" }));
  const save = el("button", { type: "submit", class: "primary" }, "Save");
  const form = el("form", { class: "studio" },
    el("h3", {}, `Figures from ${NAMES[report.platform]} Studio`),
    el("div", { class: "fields" }, fields.map(([, label], i) => field(label, inputs[i]))),
    el("p", { class: "muted" }, "Every field is optional; empty it to remove the figure. Kept on the server with today's date and view count."),
    el("div", { class: "actions" }, save,
      el("button", { type: "button", onclick: () => { perf.editing = false; renderPerf(); } }, "Cancel")));
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    guard(save, async () => {
      const values = Object.fromEntries(inputs.map((input) => [input.name, input.value]));
      await api(`/api/studio-figures/${report.platform}/${encodeURIComponent(report.id)}`, values, { [report.platform]: report.account });
      if (perf) perf.editing = false;
      toast("Saved on the server.");
      await loadReports();
    });
  });
  return form;
}

function studioButton(report) {
  if (!STUDIO[report.platform]) return null; // YouTube: nothing is typed, everything is read
  const filled = STUDIO[report.platform].some(([key]) => report.studio[key]);
  return el("button", { type: "button", class: "studiobutton",
    onclick: () => { perf.editing = true; renderPerf(); $("dbody").querySelector("form.studio input")?.focus(); } },
  `${filled ? "Edit" : "Add"} ${NAMES[report.platform]} Studio figures`);
}

// ------------------------------------------------------------- retention curve
function retentionChart(rows, seconds, drop) {
  const narrow = phone.matches;
  const w = narrow ? 360 : 832, h = narrow ? 200 : 220, left = 42, right = 8, top = 10, bottom = 24;
  const top_ = Math.max(1.2, ...rows.map((r) => r.audienceWatchRatio));
  const x = (share) => left + share * (w - left - right);
  const y = (v) => top + (1 - v / top_) * (h - top - bottom);
  const at = (share) => (seconds ? `${(share * seconds).toFixed(1)} s` : percent(share));
  const svg = svgNode("svg", { viewBox: `0 0 ${w} ${h}`, class: "chart", role: "img", "aria-label": "audience retention" });
  if (drop && seconds) {
    svg.append(svgNode("rect", { x: x(drop.start / seconds), y: top, width: x(drop.end / seconds) - x(drop.start / seconds),
      height: h - top - bottom, class: "drop" }));
  }
  for (const v of [0, 0.5, 1]) {
    svg.append(svgNode("line", { x1: left, x2: w - right, y1: y(v), y2: y(v), class: v === 1 ? "full" : "grid" }),
      svgNode("text", { x: left - 5, y: y(v) + 4, "text-anchor": "end" }, percent(v)));
  }
  const ticks = [[0, "start"], [1, "end"]];
  if (seconds > 4) {
    const share = 3 / seconds;
    ticks.push([share, "middle"]);
    svg.append(svgNode("line", { x1: x(share), x2: x(share), y1: top, y2: h - bottom, class: "hookline" }));
  }
  if (drop && seconds && drop.start / seconds > 0.25 && drop.start / seconds < 0.85) ticks.push([drop.start / seconds, "middle"]);
  for (const [share, anchor] of ticks) {
    const label = seconds ? `${Math.round(share * seconds)} s` : percent(share);
    svg.append(svgNode("text", { x: x(share), y: h - 6, "text-anchor": anchor }, label));
  }
  svg.append(svgNode("polyline", { class: "line",
    points: rows.map((r) => `${x(r.elapsedVideoTimeRatio).toFixed(1)},${y(r.audienceWatchRatio).toFixed(1)}`).join(" ") }));
  const dot = svgNode("circle", { r: 4.5, class: "cursor", visibility: "hidden" });
  svg.append(dot);
  const readout = el("div", { class: "muted readout" }, "Touch or hover the curve to read it. Above the dashed 100 % line: replays.");
  const read = (e) => { // mouse and finger: the nearest point of the curve
    const box = svg.getBoundingClientRect();
    const share = ((e.clientX - box.left) / box.width * w - left) / (w - left - right);
    const row = rows.reduce((a, b) => (Math.abs(b.elapsedVideoTimeRatio - share) < Math.abs(a.elapsedVideoTimeRatio - share) ? b : a));
    dot.setAttribute("cx", x(row.elapsedVideoTimeRatio));
    dot.setAttribute("cy", y(row.audienceWatchRatio));
    dot.setAttribute("visibility", "visible");
    readout.textContent = translate(`At ${at(row.elapsedVideoTimeRatio)}: ${percent(row.audienceWatchRatio)}`);
  };
  svg.addEventListener("pointermove", read);
  svg.addEventListener("pointerdown", read);
  return [svg, readout];
}

// YouTube curve, sources, countries and audience: read when the window is opened
function detailsOf(id) {
  let known = details.get(id);
  if (!known || Date.now() - known.at > (known.result?.available === false ? 60000 : 600000)) {
    known = { at: Date.now(), result: known?.result };
    details.set(id, known);
    const store = (result) => {
      details.set(id, { at: Date.now(), result });
      if (perf?.id === id && !perf.editing) renderPerf();
    };
    api(`/api/youtube/videos/${encodeURIComponent(id)}/analytics`, undefined, scopeFor("youtube", id)).then(store)
      .catch((e) => store({ available: false, reason: e.message }));
  }
  return known.result;
}

function fold(name, summary, ...content) {
  const box = el("details", { class: "fold", open: perf.folds[name] },
    el("summary", {}, el("strong", {}, name), " ", el("span", { class: "muted" }, summary)),
    el("div", { class: "foldbody" }, content));
  box.addEventListener("toggle", () => { if (perf) perf.folds[name] = box.open; });
  return box;
}

const panel = (title, ...content) => el("section", { class: "panel" }, el("h3", {}, title), content);

function earlyViews(report) {
  if (!report.views24) return "Views at 24 h: not recorded";
  const middle = report.views24.median;
  return `${num(report.views24.value)} views at 24 h${middle === null || middle === undefined ? "" : ` (median ${num(Math.round(middle))})`}`;
}

function youtubeSections(p, report) {
  const s = detailsOf(p.id);
  if (!s) return [nothing("Loading the curve, the sources and the audience…")];
  if (!s.available) return [el("div", { class: "warn" }, s.reason)];
  const drop = report.watch.drop || s.drop;
  const countries = (s.countries || []).slice(0, 5);
  const best = countries[0] ? `mostly ${countryName(countries[0].country)}` : "no data yet";
  return [
    panel("Audience retention",
      drop ? el("p", { class: "dropnote" }, `Biggest drop: ${drop.start}–${drop.end} s${drop.segment ? ` (segment “${drop.segment}”)` : ""}, −${drop.points} pts`) : null,
      s.retention.length ? retentionChart(s.retention, p.duration, drop) : nothing("No retention curve yet: YouTube needs more views or more time.")),
    fold("Reach", earlyViews(report),
      s.sources.length ? [heading("Where views come from"), bars(s.sources.slice(0, 5)
        .map((r) => [SOURCES[r.insightTrafficSourceType] || r.insightTrafficSourceType, r.views, num(r.views)]))]
        : nothing(report.waiting ? "Sources arrive with YouTube Analytics, 2 to 3 days after publication." : "No source data yet."),
      hours(p), p.trend?.length > 1 ? [heading("Views over time"), sparkline(p.trend)] : null),
    fold("Audience", best,
      el("div", { class: "columns" },
        el("div", {}, heading("Countries, in views"), countries.length ? countryBars(countries) : nothing("No data yet.")),
        el("div", {}, heading("Age and gender of viewers"), ageBars(s.viewers)))),
  ];
}

function tiktokSections(p, report) {
  return [fold("Reach", earlyViews(report),
    hours(p), p.trend?.length > 1 ? [heading("Views over time"), sparkline(p.trend)] : nothing("Not enough collections for a trend yet."),
    nothing("TikTok's API gives no sources, countries, ages or genders: see TikTok Studio."))];
}

// --------------------------------------------------------------- the window
const hasDetails = (p) => Boolean(p.id) && (p.platform === "youtube" || p.platform === "tiktok");

function findVideo(platform, id) {
  for (const video of data?.videos || []) {
    const p = video.platforms.find((row) => row.platform === platform && row.id === id);
    if (p) return { video, p };
  }
  return null;
}

function age(iso) {
  const hours = (Date.now() - new Date(iso).getTime()) / 3600000;
  if (!iso || Number.isNaN(hours) || hours < 0) return null;
  return hours < 48 ? `${Math.max(Math.round(hours), 1)} h ago` : `${Math.round(hours / 24)} days ago`;
}

function footnote(report) {
  const platform = NAMES[report.platform];
  const compared = report.peers >= reports.rules.minPeers
    ? `Compared with the median of your ${report.peers} other ${platform} videos of at least ${reports.rules.peerViews} views. ▲ 10 % or more above it · = within 10 % · ▼ 10 % or more below.`
    : `Default thresholds until ${reports.rules.minPeers} other ${platform} videos have ${reports.rules.peerViews} views (${report.peers} so far). ▲ good · = average · ▼ weak.`;
  const source = report.platform !== "youtube" ? ""
    : report.waiting ? " Views, comments and likes are the live counters of the YouTube API, which can trail YouTube Studio on a new video."
      : ` Ratios use the ${num(report.base_views)} views of YouTube Analytics, a few days behind the live counter${details.get(report.id)?.result?.until ? ` (data up to ${when(details.get(report.id).result.until)})` : ""}.`;
  return el("p", { class: "muted" }, compared + source);
}

function renderPerf() {
  const found = perf && findVideo(perf.platform, perf.id);
  if (!found) return;
  const { video, p } = found;
  const report = reportOf(p.platform, p.id);
  const tabs = video.platforms.filter(hasDetails).map((row) => el("button", {
    type: "button", class: row === p ? `tab active ${row.platform}` : "tab", "aria-pressed": String(row === p),
    onclick: () => showPerformance(video, row),
  }, NAMES[row.platform]));
  const meta = [p.duration ? duration(p.duration) : null, p.published ? `published ${when(p.published.slice(0, 10))}` : null,
    age(p.published)].filter(Boolean).join(" · ");
  const head = el("div", { class: "perfhead" }, tabs,
    el("span", { class: "muted grow" }, meta),
    el("span", { class: "bigviews" }, `${num(p.views)} views`),
    p.delta24 ? el("span", {}, delta(p.delta24), el("span", { class: "muted" }, " in 24 h")) : null,
    link(p.url, "Open"));
  let content;
  if (!report) {
    content = [reportsError ? el("div", { class: "warn" }, reportsError) : nothing("Loading…")];
  } else {
    content = [
      el("div", { class: "verdict" }, el("h3", {}, report.verdict.title), el("p", {}, report.verdict.advice)),
      el("div", { class: "pillars" }, ORDER[p.platform].map((pillar, i) => pillarCard(report, pillar, i))),
      perf.editing && STUDIO[report.platform] ? studioForm(report) : studioButton(report),
      p.platform === "youtube" ? youtubeSections(p, report) : tiktokSections(p, report),
      footnote(report),
    ];
  }
  const scroll = $("dialog").scrollTop; // new figures must not move what is being read
  $("dbody").replaceChildren(...[head, content].flat(Infinity).filter(Boolean));
  $("dialog").scrollTop = scroll;
}

function showPerformance(video, p) {
  hideTip();
  openComments = null;
  openDialog(video.title); // resets perf
  $("dialog").classList.add("perfbox");
  perf = { platform: p.platform, id: p.id, editing: false, folds: { Reach: true, Audience: true } };
  renderPerf();
  if (!reports) loadReports().catch(() => {});
}

// ------------------------------------------------------------ hover summary
function videoDetails(video, p) {
  const report = reportOf(p.platform, p.id);
  const rows = report ? ORDER[p.platform].map((pillar) => {
    const name = report.pillars[pillar];
    const metric = name ? report.metrics[name] : null;
    return el("div", { class: "summaryline" },
      el("span", {}, el("strong", {}, PILLARS[pillar]), " ",
        el("span", { class: "muted" }, name ? { hook3: "at 3 s", hook2: "at 2 s", stayed: "stayed", watched: "average", shares: "shares /1,000" }[name] : "")),
      el("strong", { class: "summaryvalue" }, metric ? figure(name, metric.value) : "—"),
      metric ? grade(metric, report.enough || report.waiting) || el("span", {})
        : el("span", { class: "muted" }, report.waiting ? "waiting" : p.platform === "tiktok" ? "not entered" : "no data"));
  }) : null;
  return [
    tipHead(video.title, [NAMES[p.platform], p.duration ? duration(p.duration) : null, `${num(p.views)} views`,
      p.delta24 ? `${p.delta24 > 0 ? "+" : ""}${num(p.delta24)} in 24 h` : null].filter(Boolean).join(" · "), p.platform),
    report ? [el("p", {}, el("strong", {}, report.verdict.title)), rows] : nothing(reportsError || "Loading…"),
    el("button", { type: "button", class: "primary fullstats", onclick: () => showPerformance(video, p) }, "Full stats"),
  ];
}

// ------------------------------------------------------------ Next video tab
function lessonCard(pillar, lesson) {
  if (!lesson) {
    return el("section", { class: "pillar" }, el("div", { class: "phead" }, el("h3", {}, PILLARS[pillar])),
      el("div", { class: "muted" }, "Not enough data yet."));
  }
  const name = lesson.metric;
  const state = { Keep: "good", Adjust: "average", Change: "weak" }[lesson.tag];
  return el("section", { class: "pillar" },
    el("div", { class: "phead" }, el("h3", {}, PILLARS[pillar]), el("span", { class: `grade ${state}` }, lesson.tag)),
    el("div", {}, el("span", { class: "lvalue" }, figure(name, lesson.median)), ` median, ${FIGURES[name].label.toLowerCase()}`),
    el("div", {}, el("strong", {}, "Best: "), `${lesson.best.title}, ${figure(name, lesson.best.value)}`),
    lesson.weakest ? el("div", {}, el("strong", {}, "Weakest: "), `${lesson.weakest.title}, ${figure(name, lesson.weakest.value)}`) : null,
    el("div", { class: "plines" }, lesson.tip));
}

function lessonRow(video) {
  const cell = (pillar) => {
    const c = video.pillars[pillar];
    return c ? el("span", { class: c.status ? `mark-${c.status}` : "" }, `${SYMBOLS[c.status] || ""} ${figure(c.metric, c.value)}`) : "—";
  };
  const open = findVideo(video.platform, video.id);
  return el("tr", {},
    el("td", {}, open ? el("button", { type: "button", class: "title", onclick: () => showPerformance(open.video, open.p) }, el("strong", {}, video.title))
      : el("strong", {}, video.title), el("div", { class: "muted" }, when((video.published || "").slice(0, 10)))),
    Object.keys(PILLARS).map((pillar) => el("td", {}, cell(pillar))),
    el("td", {}, video.drop ? [`${video.drop.start}–${video.drop.end} s`,
      video.drop.segment ? el("div", { class: "muted" }, `segment “${video.drop.segment}”`) : null] : "—"),
    el("td", {}, video.verdict.advice));
}

function renderNext() {
  const box = $("next");
  if (!reports) {
    box.replaceChildren(nothing(reportsError || "Loading…"));
    return;
  }
  const platforms = Object.entries(reports.brief.platforms);
  box.replaceChildren(
    el("div", { class: "nexthead" }, el("h2", {}, "Lessons for the next video"),
      el("button", { type: "button", class: "primary", onclick: (e) => guard(e.currentTarget, () => copy(reports.markdown, "Lessons")) }, "Copy for creation")),
    ...(platforms.length ? [] : [nothing("No video collected yet.")]),
    ...platforms.map(([platform, d]) => el("div", { class: "lessons" },
      el("h3", { class: `plat ${platform}` }, `${NAMES[platform]} · ${d.videos.length} video(s) with a verdict${d.waiting.length ? `, ${d.waiting.length} waiting` : ""}`),
      d.priority ? el("div", { class: "priority" }, el("div", { class: "label" }, `Priority: ${d.priority.pillar}`),
        el("h3", {}, d.priority.headline), el("p", {}, d.priority.detail)) : null,
      d.videos.length ? [
        el("div", { class: "pillars" }, Object.keys(PILLARS).map((pillar) => lessonCard(pillar, d.pillars[pillar]))),
        el("div", { class: "panel scroll" }, el("table", {},
          el("thead", {}, el("tr", {}, ["Video", "Hook", "Retention", "Spread", "Biggest drop", "Advice"].map((t) => el("th", {}, t)))),
          el("tbody", {}, d.videos.map(lessonRow)))),
      ] : nothing(platform === "tiktok" ? "No verdict yet: a video needs enough views." : "No verdict yet: a video needs enough views and its YouTube Analytics figures."),
      d.waiting.length ? el("p", { class: "muted" }, "Not judged yet: ",
        d.waiting.map((w) => `${w.title} (${w.reason[0].toLowerCase()}${w.reason.slice(1)})`).join("; "), ".") : null)),
    el("p", { class: "muted" }, "With few videos, these are leads to test, not proven rules."));
}
