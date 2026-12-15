"use strict";
// Related videos: the Shorts whose text sends to a lesson, each with the lesson to choose as "Related video" in
// YouTube Studio. The YouTube API can neither read nor write that field, so what is done is ticked by hand (kept
// in this browser).

const RELATED_DONE = "vs-related-done";
let relatedShowDone = false;

function relatedDone() {
  try { return new Set(JSON.parse(localStorage.getItem(RELATED_DONE)) || []); } catch { return new Set(); }
}

function setRelatedDone(id, done) {
  const all = relatedDone();
  all[done ? "add" : "delete"](id);
  try { localStorage.setItem(RELATED_DONE, JSON.stringify([...all])); } catch { toast("This browser cannot keep the tick.", true); }
}

// {video, row, lesson} of every Short with a YouTube video and a link to another video, the next to go out first
function relatedShorts() {
  const byId = new Map(data.videos.filter((v) => v.youtube_id).map((v) => [v.youtube_id, v]));
  return data.videos.flatMap((video) => {
    if (video.format !== "short") return [];
    const lessonId = video.links?.[0];
    if (!lessonId) return [];
    return video.platforms.filter((r) => r.platform === "youtube" && r.id)
      .map((row) => ({ video, row, lessonId, lesson: byId.get(lessonId) }));
  }).sort((a, b) => String(a.row.at || "").localeCompare(String(b.row.at || "")));
}

function relatedCard({ video, row, lessonId, lesson }) {
  const lessonRow = lesson?.platforms.find((r) => r.platform === "youtube" && r.id === lessonId);
  const lessonTitle = lessonRow?.title || lesson?.title;
  return el("article", {},
    el("div", { class: "vhead" }, el("strong", {}, raw(row.title || video.title)),
      el("span", { class: `badge ${row.state}` }, row.label),
      el("span", { class: "muted" }, [row.account, when(row.at)].filter(Boolean).join(" · "))),
    el("div", {}, el("span", { class: "muted" }, "Lesson:"), " ", raw(lessonTitle || `https://youtu.be/${lessonId}`)),
    lessonRow && !["public", "unlisted"].includes(lessonRow.state)
      ? el("div", { class: "warn" }, "The lesson is not public yet: YouTube may not offer it.") : null,
    relatedActions(row, lessonTitle));
}

// the Short opened in Studio, what to search for there, and the tick
function relatedActions(row, lessonTitle) {
  const studio = `https://studio.youtube.com/video/${encodeURIComponent(row.id)}/edit`;
  return el("div", { class: "actions" },
    link(studio, "Open in Studio"),
    el("button", { type: "button", onclick: (e) => guard(e.currentTarget, () => copy(studio, "Studio link")) }, "Copy Studio link"),
    lessonTitle ? el("button", { type: "button", onclick: (e) => guard(e.currentTarget, () => copy(lessonTitle, "Lesson title")) }, "Copy lesson title") : null,
    el("label", { class: "checkline" }, el("input", { type: "checkbox", checked: relatedDone().has(row.id),
      onchange: (e) => { setRelatedDone(row.id, e.target.checked); renderRelated(); } }), " ", el("span", {}, "Done")));
}

// the same for one project, under the YouTube texts of its "Video info"
function relatedInfo(folder) {
  if (!data) return [];
  return relatedShorts().filter((s) => s.video.folder === folder).map(({ row, lessonId, lesson }) => {
    const title = lesson?.platforms.find((r) => r.platform === "youtube" && r.id === lessonId)?.title || lesson?.title;
    const text = title || `https://youtu.be/${lessonId}`; // the address when the lesson is not listed
    return el("div", { class: "infofield" },
      el("div", { class: "infohead" }, el("strong", {}, "Similar video"),
        el("button", { type: "button", onclick: (e) => guard(e.currentTarget, () => copy(text, "Similar video")) }, "Copy")),
      el("div", { class: "infotext" }, raw(text)),
      relatedActions(row, null)); // "Copy" above already copies the title
  });
}

function renderRelated() {
  if (!data) return;
  const done = relatedDone();
  const all = relatedShorts();
  const left = all.filter((s) => !done.has(s.row.id));
  const shown = relatedShowDone ? all : left;
  $("related-count").textContent = left.length;
  $("related-count").hidden = !left.length;
  $("related").replaceChildren(
    el("p", { class: "note" }, "In YouTube Studio, open the Short, choose the lesson in \"Related video\" and save, then tick it here. The YouTube API cannot do it."),
    el("label", { class: "checkline" }, el("input", { type: "checkbox", checked: relatedShowDone,
      onchange: (e) => { relatedShowDone = e.target.checked; renderRelated(); } }), " ", el("span", {}, "Show done")),
    ...(shown.length ? shown.map(relatedCard) : [el("p", { class: "muted" }, "No Short left to link.")]));
}
