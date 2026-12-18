"""Prepare the publication folder of a Godot film (subtitles, chapters, thumbnail) for video-studio.
usage: godot_export.py <video dir (…/partie-1/fr)> <generation, e.g. g002> <studio folder name>
Writes <video-studio>/videos/<name>/output/{<name>.mp4, <name>.srt, thumbnail candidates} and prints the chapters."""
import json, os, re, subprocess, sys, shutil
from pathlib import Path
for d in ["core", "montage", "publication"]:
    sys.path.insert(0, os.path.join("C:/Workspace/creation-studio", d))
sys.path.insert(0, "C:/Workspace/creation-studio")
import publication as P

vdir, gen, name = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
lang = vdir.name
godot = vdir / "6_videos" / "godot" / gen
fab = vdir / "_fabrication"
script = {s["id"]: s for s in json.loads((fab / "script.json").read_text("utf-8"))["scenes"]}
life = json.loads((fab / "life.json").read_text("utf-8"))["scenes"]

def dur(f):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)], text=True))

files = [l.split("'")[1] for l in (godot / "video_godot.txt").read_text("utf-8").splitlines() if l.startswith("file")]
offset = 0.0
for f in files:
    if Path(f).name.startswith("module_intro"):
        offset += dur(f)
    else:
        break
total = dur(godot / "video_godot.mp4")
starts, acc = {}, 0.0
for f in files:
    m = re.match(r"\d+_(\w+?)_\d+m", Path(f).name)
    if m:
        starts.setdefault(m[1], acc)
    acc += dur(f)
t, cues, scenes = offset, [], []
for sc in life:
    sid = sc["id"]
    s = script[sid]
    t = starts.get(sid, t)
    scenes.append((s.get("phase", ""), t))
    for x in sc.get("lines", []):
        rep = s["repliques"][x["i"]] if x["i"] < len(s["repliques"]) else None
        if not rep or rep.get("choeur"):
            continue
        cues += P.cues(rep["texte"], t + x["t0"], t + x["t1"])
    t += sc["duration_s"]
print("scenes end", round(t, 2), "film", round(total, 2), "(outro", round(total - t, 2), ")")
cues.sort()
out = Path("C:/Workspace/video-studio/videos") / name / "output"
out.mkdir(parents=True, exist_ok=True)
(out / f"{name}.srt").write_text(P.srt(cues), encoding="utf-8")
found = P.chapters(scenes, total, lang)
print(P.chapter_text(found))
print(len(cues), "cues")
dst = out / f"{name}.mp4"
if not dst.exists():
    shutil.copy2(godot / "video_godot.mp4", dst)
print(dst, dst.stat().st_size)
