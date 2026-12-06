"""Statistics per account: separate folders, merged view of one scope, migration of the old files."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "stats"))

import collect  # noqa: E402
import diagnose  # noqa: E402
import feedback  # noqa: E402
import watch  # noqa: E402
from common import PublishError, record  # noqa: E402

CHANNELB = {"youtube": "ChannelB"}


@pytest.fixture
def stats(tmp_path, monkeypatch):
    monkeypatch.setattr(collect, "ROOT", tmp_path)
    monkeypatch.setattr(collect, "STATS", tmp_path / "stats")
    monkeypatch.setenv("VS_YOUTUBE_ACCOUNTS", "ChannelB,Other")
    monkeypatch.setenv("VS_TIKTOK_ACCOUNTS", "ChannelB")
    return tmp_path / "stats"


def yt(video_id, views=10):
    return {"platform": "youtube", "id": video_id, "title": video_id, "views": views, "likes": 1,
            "comments": 0, "shares": None, "published": "2026-12-01T10:00:00+00:00"}


def tt(video_id, views=5):
    return yt(video_id, views) | {"platform": "tiktok", "shares": 0}


def test_scope(stats):
    assert collect.scope_of() == {"youtube": "default", "tiktok": "default", "instagram": "default"}
    assert collect.scope_of({"youtube": "channelb"})["youtube"] == "ChannelB"
    with pytest.raises(PublishError):
        collect.scope_of({"youtube": "Ghost"})
    with pytest.raises(PublishError):
        collect.scope_of({"youtube": "../x"})


def test_accounts_do_not_see_each_other(stats):
    collect.write_state({"collected_at": "2026-12-01T00:00:00+00:00", "videos": [yt("a"), tt("t")],
                         "comments": [{"id": "c"}]})
    collect.write_state({"collected_at": "2026-12-02T00:00:00+00:00", "videos": [yt("b")],
                         "comments": [{"id": "d"}]}, CHANNELB, ("youtube",))
    default, channelb = collect.load_state(), collect.load_state(CHANNELB)
    assert [v["id"] for v in default["videos"]] == ["a", "t"] and default["comments"] == [{"id": "c"}]
    assert [v["id"] for v in channelb["videos"]] == ["b", "t"]  # its own YouTube, the default TikTok
    assert channelb["comments"] == [{"id": "d"}]
    assert (stats / "youtube" / "ChannelB" / "latest.json").is_file()
    assert [v["id"] for v in collect.load_state(CHANNELB, ("youtube",))["videos"]] == ["b"]
    assert collect.load_state({"youtube": "Other"}, ("youtube",)) == {}  # never collected


def test_oldest_collection_decides_freshness(stats):
    collect.write_state({"collected_at": "2026-12-01T00:00:00+00:00", "videos": []}, None, ("youtube",))
    collect.write_state({"collected_at": "2026-12-03T00:00:00+00:00", "videos": []}, None, ("tiktok",))
    assert collect.load_state()["collected_at"] == "2026-12-01T00:00:00+00:00"


def test_history_per_account(stats):
    collect.append_history([yt("a", 10), tt("t", 5)], "2026-12-01T00:00:00+00:00",
                           {"youtube": {"followers": 3}})
    collect.append_history([yt("b", 99)], "2026-12-01T06:00:00+00:00", {"youtube": {"followers": 8}}, CHANNELB)
    assert [(h["id"], h.get("followers")) for h in collect.load_history()] == [
        ("a", None), (collect.ACCOUNT_ID, 3), ("t", None)]
    assert [(h["id"], h["views"] if "views" in h else h["followers"]) for h in collect.load_history(CHANNELB, ("youtube",))] == [
        ("b", 99), (collect.ACCOUNT_ID, 8)]
    assert (stats / "youtube" / "ChannelB" / "history.jsonl").is_file()


def test_collect_one_account(stats, monkeypatch):
    asked = []
    monkeypatch.setattr(collect, "youtube_collect",
                        lambda comments, svc, account: asked.append(account) or ([yt("b")], [], "UCl"))
    monkeypatch.setattr(collect, "youtube_account", lambda svc, account: {"followers": 4, "videos": 1, "views": 9})
    monkeypatch.setattr(collect, "tiktok_collect", lambda account=None: pytest.fail("TikTok is not asked"))
    state = collect.collect(scope=CHANNELB, platforms=("youtube",))
    assert asked == ["ChannelB"] and [v["id"] for v in state["videos"]] == ["b"]
    assert collect.load_state(CHANNELB, ("youtube",))["channel_id"] == "UCl"
    assert collect.load_state() == {}  # the default accounts were not touched
    assert collect.load_history(CHANNELB, ("youtube",))[-1]["followers"] == 4


def test_local_videos_follow_the_account(stats, tmp_path):
    folder = tmp_path / "videos" / "2026-12-01_x"
    (folder / "output").mkdir(parents=True)
    (folder / "output" / "c.mp4").write_bytes(b"x")
    (folder / "publish.json").write_text(json.dumps({"video": "output/c.mp4", "title": "X"}), encoding="utf-8")
    video = folder / "output" / "c.mp4"
    record(video, "youtube", {"id": "ydef"})
    record(video, "youtube", {"id": "ylum"}, "ChannelB")
    assert collect.local_videos()[0]["youtube_id"] == "ydef"
    [channelb] = collect.local_videos(CHANNELB)
    assert channelb["youtube_id"] == "ylum" and channelb["published"]["youtube"]["account"] == "ChannelB"
    assert collect.match_youtube(yt("ylum"), [channelb]) == "2026-12-01_x"
    assert collect.match_youtube(yt("ydef"), [channelb]) is None


# ---------------------------------------------------------------- hand-typed and Analytics
def test_typed_figures_and_analytics_per_account(stats):
    diagnose.save_studio("tiktok", {"tiktok:t": {"favourites": {"value": 3}}})
    diagnose.save_studio("tiktok", {"tiktok:u": {"favourites": {"value": 9}}}, {"tiktok": "ChannelB"})
    assert list(diagnose.load_studio()) == ["tiktok:t"]
    assert list(diagnose.load_studio({"tiktok": "ChannelB"})) == ["tiktok:u"]
    watch.save_snapshot({"y": {"views": 1}})
    watch.save_snapshot({"z": {"views": 2}}, "ChannelB")
    assert watch.load_snapshot()["videos"] == {"y": {"views": 1}}
    assert watch.load_snapshot("channelb")["videos"] == {"z": {"views": 2}}
    assert watch.load_snapshot("Other") == {}


def test_lessons_file_name(stats):
    assert feedback.output_name(collect.scope_of()) == "RETOURS.md"
    assert feedback.output_name(collect.scope_of(CHANNELB)) == "RETOURS.youtube-ChannelB.md"
    assert feedback.output_name(collect.scope_of(CHANNELB | {"tiktok": "ChannelB"})) == \
        "RETOURS.youtube-ChannelB.tiktok-ChannelB.md"


# ----------------------------------------------------------------------------- migration
def legacy(stats):
    stats.mkdir(parents=True)
    state = {"collected_at": "2026-12-01T00:00:00+00:00", "videos": [yt("a"), tt("t")], "comments": [{"id": "c"}],
             "accounts": {"youtube": {"followers": 3}, "tiktok": {"followers": 2}},
             "errors": ["TikTok: scope", "YouTube account: quota"], "failed": ["tiktok"], "channel_id": "UCme"}
    (stats / "latest.json").write_text(json.dumps(state), encoding="utf-8")
    lines = [{"ts": "t1", "platform": "youtube", "id": "a", "views": 1}, {"ts": "t1", "platform": "tiktok", "id": "t",
             "views": 2}, {"ts": "t2", "platform": "youtube", "id": "a", "views": 3}]
    (stats / "history.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
    (stats / "analytics.json").write_text('{"videos": {"a": {}}}', encoding="utf-8")
    (stats / "studio.json").write_text(json.dumps({"tiktok:t": {"x": 1}, "youtube:a": {"y": 2}}), encoding="utf-8")
    (stats / "RETOURS.md").write_text("lessons", encoding="utf-8")
    return state


def test_migration_splits_the_old_files(stats):
    state = legacy(stats)
    before = collect.read_json(stats / "latest.json")
    assert collect.migrate_legacy()
    moved = collect.load_state({"youtube": "default", "tiktok": "default"})
    assert moved == {"collected_at": state["collected_at"], "videos": state["videos"], "comments": [{"id": "c"}],
                     "accounts": state["accounts"], "errors": state["errors"] and moved["errors"],
                     "failed": ["tiktok"], "channel_id": "UCme"}
    assert sorted(moved["errors"]) == sorted(state["errors"])
    assert [(h["platform"], h["views"]) for h in collect.load_history()] == [
        ("youtube", 1), ("youtube", 3), ("tiktok", 2)]
    assert watch.load_snapshot()["videos"] == {"a": {}}
    assert set(diagnose.load_studio()) == {"tiktok:t", "youtube:a"}
    for name in ("latest.json", "history.jsonl", "analytics.json", "studio.json"):  # moved, kept
        assert not (stats / name).exists() and (stats / "before-accounts" / name).exists()
    assert collect.read_json(stats / "before-accounts" / "latest.json") == before
    assert (stats / "RETOURS.md").exists()  # outputs stay where the scripts copy them from
    assert not collect.migrate_legacy()  # nothing left to do


def test_migration_never_overwrites(stats):
    legacy(stats)
    collect.write_state({"collected_at": "x", "videos": [yt("new")]}, None, ("youtube",))
    assert not collect.migrate_legacy()
    assert (stats / "latest.json").exists()  # left in place
    assert [v["id"] for v in collect.load_state(None, ("youtube",))["videos"]] == ["new"]


def test_nothing_to_migrate(stats):
    assert not collect.migrate_legacy()


def test_recent_sampling_goes_on_after_a_channel_fails(stats, monkeypatch):
    monkeypatch.setenv("VS_YOUTUBE_ACCOUNTS", "ChannelB,Other")
    seen = []

    def fake(account=None):
        seen.append(account)
        if account == "ChannelB":
            raise PublishError("no token")
        return 0

    monkeypatch.setattr(collect, "collect_recent", fake)
    monkeypatch.setattr("sys.argv", ["collect.py", "--recent"])
    assert collect.main() == 1                      # the failure is reported…
    assert seen == ["default", "ChannelB", "Other"]  # …after every channel was tried


def test_recent_sampling_of_a_new_account_is_not_a_failure(stats, monkeypatch):
    """No full collection yet (account just added): nothing to refresh, and the timer must not fail."""
    monkeypatch.setenv("VS_YOUTUBE_ACCOUNTS", "ChannelB")
    assert collect.collect_recent(svc=object(), account="ChannelB") == 0
