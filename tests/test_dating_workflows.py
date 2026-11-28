"""Dating workflows: migrate schedules, once runs, run now."""

from datetime import datetime

import pytest

from backend import dating_schedule as ds

LON = ds.london_tz()


def _ts(y, mo, d, h, mi):
    return datetime(y, mo, d, h, mi, tzinfo=LON).timestamp()


def _sch(**kw):
    raw = {
        "items": [{"app": "bumble", "count": 20}],
        "time": "09:30",
        "device_id": "android_x",
    }
    raw.update(kw)
    return ds.normalize(raw)


def test_migrate_legacy_schedule_gets_run_mode_and_name():
    legacy = {
        "id": "sch_old",
        "items": [{"app": "com.bumble.app", "runs": 1, "count": 10}],
        "time": "21:00",
        "days": [],
        "enabled": True,
        "device_id": "android_x",
    }
    m = ds.migrate_schedule(legacy)
    assert m["run_mode"] == "schedule"
    assert m["name"] == "Bumble"
    assert "run_at" not in m or m.get("run_at") in (None, "")


def test_normalize_once_run_at():
    s = _sch(run_mode="once", run_at="2026-11-28T20:15", time="00:00")
    assert s["run_mode"] == "once"
    assert s["run_at"] == "2026-11-28T20:15"
    assert s["time"] == "20:15"
    assert s["days"] == []
    assert s["id"].startswith("wf_")


def test_normalize_manual_no_schedule_no_fire():
    s = _sch(name="Best Apps", run_mode="manual", time="")
    assert s["run_mode"] == "manual"
    assert s["name"] == "Best Apps"
    assert s["time"] == "20:00"
    assert s["days"] == []
    assert "run_at" not in s or not s.get("run_at")
    now = _ts(2026, 11, 28, 20, 0)
    assert ds.next_run(s, now) is None
    assert ds.due_slot(s, now) is None
    enriched = ds.with_next(s, now)
    assert enriched["next_run"] is None
    assert enriched["next_run_label"] is None
    # Manual must not fire even when the placeholder time matches
    saved, put = [], []
    res = ds.fire_due(
        now,
        load=lambda: [s],
        save=lambda x: saved.append(list(x)),
        recent_jobs=lambda: [],
        put_job=put.append,
        reachable=lambda _d: True,
    )
    assert res == []
    assert put == []


def test_once_due_and_disables_after_fire():
    s = _sch(run_mode="once", run_at="2026-11-24T09:30")
    now = _ts(2026, 11, 24, 9, 31)
    assert ds.due_slot(s, now) is not None
    saved, put = [], []
    res = ds.fire_due(
        now,
        load=lambda: [s],
        save=lambda x: saved.append(list(x)),
        recent_jobs=lambda: [],
        put_job=put.append,
        reachable=lambda _d: True,
    )
    assert res[0]["result"] == "queued"
    assert put and put[0].get("workflow_id") == s["id"]
    assert s["enabled"] is False
    assert saved


def test_run_now_queues_and_updates():
    s = _sch(name="Evening Bumble")
    store = [s]
    put = []

    def save(rows):
        store[:] = rows

    res = ds.run_now(
        s["id"],
        load=lambda: store,
        save=save,
        recent_jobs=lambda: [],
        put_job=put.append,
        reachable=lambda _d: True,
    )
    assert res["result"] == "queued" and put
    assert "run now" in (store[0].get("last_result") or "")


def test_run_now_missing_raises():
    with pytest.raises(ds.ScheduleError):
        ds.run_now(
            "missing",
            load=lambda: [],
            save=lambda _x: None,
            recent_jobs=lambda: [],
            put_job=lambda _j: None,
            reachable=lambda _d: True,
        )


def test_with_next_steps_label():
    s = _sch(
        items=[
            {"app": "bumble", "runs": 2, "count": 5},
            {"app": "hinge", "runs": 1, "count": 3},
        ]
    )
    out = ds.with_next(s, _ts(2026, 11, 24, 8, 0))
    assert out["run_mode"] == "schedule"
    assert "Bumble" in out["steps_label"]
    assert out["next_run_label"]


def test_schedule_still_fires_like_r44():
    s = _sch(days=[1])  # Tuesday
    now = _ts(2026, 11, 24, 9, 31)
    put = []
    res = ds.fire_due(
        now,
        load=lambda: [s],
        save=lambda _x: None,
        recent_jobs=lambda: [],
        put_job=put.append,
        reachable=lambda _d: True,
    )
    assert res[0]["result"] == "queued" and put


def test_normalize_rejects_coming_soon_app():
    with pytest.raises(ds.ScheduleError, match="coming soon"):
        ds.normalize(
            {
                "items": [{"app": "com.tinder", "runs": 1, "count": 5}],
                "time": "20:00",
                "device_id": "android_x",
            }
        )


def test_normalize_rejects_coming_soon_mixed_with_working():
    with pytest.raises(ds.ScheduleError, match="coming soon"):
        ds.normalize(
            {
                "items": [
                    {"app": "com.bumble.app", "runs": 1, "count": 10},
                    {"app": "com.affinityapps.blk", "runs": 1, "count": 5},
                ],
                "time": "20:00",
                "device_id": "android_x",
            }
        )


def test_legacy_workflow_keeps_coming_soon_on_partial_update():
    """Pause/enabled-only update must not 400 when a saved row has Tinder."""
    existing = {
        "id": "wf_legacy",
        "name": "Old mix",
        "enabled": True,
        "items": [
            {"app": "com.bumble.app", "runs": 1, "count": 10},
            {"app": "com.tinder", "runs": 1, "count": 5},
        ],
        "time": "20:00",
        "days": [],
        "device_id": "android_x",
        "run_mode": "schedule",
    }
    out = ds.normalize({"enabled": False}, existing=existing)
    assert out["enabled"] is False
    apps = [i["app"] for i in out["items"]]
    assert "com.bumble.app" in apps
    assert "com.tinder" in apps


def test_build_queue_skips_coming_soon_apps():
    # Legacy row may still list coming soon apps; queue must skip them.
    s = _sch(
        items=[
            {"app": "com.bumble.app", "runs": 1, "count": 10},
            {"app": "co.hinge.app", "runs": 1, "count": 3},
        ]
    )
    s["items"] = [
        {"app": "com.bumble.app", "runs": 1, "count": 10},
        {"app": "com.tinder", "runs": 2, "count": 5},
        {"app": "co.hinge.app", "runs": 1, "count": 3},
    ]
    queue, counts = ds.build_queue(s)
    assert queue == ["com.bumble.app", "co.hinge.app"]
    assert "com.tinder" not in counts
    assert counts["com.bumble.app"] == 10


def test_run_now_skips_coming_soon_only_workflow():
    s = _sch(name="Tinder only")
    # Bypass normalize so a legacy row can exist with coming soon only.
    s["items"] = [{"app": "com.tinder", "runs": 1, "count": 5}]
    put = []
    res = ds.run_now(
        s["id"],
        load=lambda: [s],
        save=lambda _x: None,
        recent_jobs=lambda: [],
        put_job=put.append,
        reachable=lambda _d: True,
    )
    assert res["result"] == "skipped: no runnable apps"
    assert put == []


def test_run_now_queues_working_apps_only_from_mixed_legacy():
    s = _sch(items=[{"app": "com.bumble.app", "runs": 1, "count": 8}])
    s["items"] = [
        {"app": "com.bumble.app", "runs": 1, "count": 8},
        {"app": "com.takimi.android", "runs": 1, "count": 5},
    ]
    put = []
    res = ds.run_now(
        s["id"],
        load=lambda: [s],
        save=lambda _x: None,
        recent_jobs=lambda: [],
        put_job=put.append,
        reachable=lambda _d: True,
    )
    assert res["result"] == "queued" and put
    assert put[0]["dating_app"] == "com.bumble.app"
    assert put[0].get("run_queue") == []


def test_run_now_stamps_session_and_workflow_name():
    s = _sch(
        name="Free Apps",
        items=[
            {"app": "com.facebook.katana", "runs": 1, "count": 5},
            {"app": "co.yellw.yellowapp", "runs": 1, "count": 5},
        ],
    )
    store = [s]
    put = []

    def save(rows):
        store[:] = rows

    res = ds.run_now(
        s["id"],
        load=lambda: store,
        save=save,
        recent_jobs=lambda: [],
        put_job=put.append,
        reachable=lambda _d: True,
    )
    assert res["result"] == "queued"
    job = put[0]
    assert job["workflow_id"] == s["id"]
    assert job["schedule_id"] == s["id"]
    assert job["workflow_name"] == "Free Apps"
    sid = job["workflow_session_id"]
    assert sid and sid == job["run_id"] == job["job_id"]
    assert res["session_id"] == sid
    assert store[0]["last_session_id"] == sid


def test_run_now_queues_when_active_instead_of_silent_skip():
    s = _sch(name="Evening")
    store = [s]

    def save(rows):
        store[:] = rows

    res = ds.run_now(
        s["id"],
        load=lambda: store,
        save=save,
        recent_jobs=lambda: [
            {
                "job_id": "task_41d68f2ef4c4d808",
                "status": "running",
                "device_id": "android_x",
            }
        ],
        put_job=lambda _j: None,
        reachable=lambda _d: True,
    )
    assert res.get("pending") is True
    assert "waiting for active run" in res["result"]
    assert store[0].get("pending_run") is True
    assert "waiting" in (store[0].get("last_result") or "")


def test_fire_due_drains_pending_when_phone_free():
    s = _sch(name="Free Apps")
    s["pending_run"] = True
    store = [s]
    put = []

    def save(rows):
        store[:] = rows

    res = ds.fire_due(
        _ts(2026, 11, 28, 20, 30),
        load=lambda: store,
        save=save,
        recent_jobs=lambda: [],
        put_job=put.append,
        reachable=lambda _d: True,
    )
    assert res and res[0].get("from_pending")
    assert res[0]["result"] == "queued" and put
    assert put[0].get("workflow_session_id")
    assert store[0].get("pending_run") is False


def test_live_session_running_shows_step_and_progress():
    s = _sch(
        name="Free Apps",
        items=[
            {"app": "com.facebook.katana", "runs": 1, "count": 5},
            {"app": "co.yellw.yellowapp", "runs": 1, "count": 5},
            {"app": "com.badoo.mobile", "runs": 1, "count": 5},
            {"app": "com.taggedapp", "runs": 1, "count": 5},
        ],
    )
    sid = "wfs_testsession01"
    s["last_session_id"] = sid
    jobs = [
        {
            "job_id": "task_yubo",
            "status": "running",
            "dating_app": "co.yellw.yellowapp",
            "workflow_id": s["id"],
            "workflow_session_id": sid,
            "run_id": sid,
            "run_queue": ["com.badoo.mobile", "com.taggedapp"],
            "state": {
                "current_app": "co.yellw.yellowapp",
                "live_messages_done": 2,
                "yubo_card": {"sent": 2},
            },
        },
        {
            "job_id": "task_fb",
            "status": "completed",
            "dating_app": "com.facebook.katana",
            "workflow_id": s["id"],
            "workflow_session_id": sid,
            "run_id": sid,
            "result": "sent 5",
            "state": {"live_messages_done": 5},
        },
    ]
    live = ds.live_session(s, jobs)
    assert live["status"] == "running"
    assert live["session_id"] == sid
    assert live["current_app"] == "co.yellw.yellowapp"
    assert live["current_app_label"] == "Yubo"
    assert live["step_index"] == 2
    assert live["step_total"] == 4
    assert live["progress"]["messages_sent"] >= 2
    enriched = ds.with_next(s, jobs=jobs)
    assert enriched["live"]["status"] == "running"
    assert "Yubo" in (enriched["live"].get("current_app_label") or "")


def test_live_session_final_per_app_results():
    s = _sch(
        name="Duo",
        items=[
            {"app": "com.bumble.app", "runs": 1, "count": 5},
            {"app": "com.badoo.mobile", "runs": 1, "count": 5},
        ],
    )
    sid = "wfs_done"
    s["last_session_id"] = sid
    jobs = [
        {
            "job_id": "task_badoo",
            "status": "failed",
            "dating_app": "com.badoo.mobile",
            "workflow_id": s["id"],
            "workflow_session_id": sid,
            "run_id": sid,
            "error": "phone offline mid run",
            "state": {},
        },
        {
            "job_id": "task_bumble",
            "status": "completed",
            "dating_app": "com.bumble.app",
            "workflow_id": s["id"],
            "workflow_session_id": sid,
            "run_id": sid,
            "result": "swiped 5",
            "state": {"swipes_done": 5},
        },
    ]
    live = ds.live_session(s, jobs)
    assert live["status"] == "failed"
    by_app = {a["app"]: a for a in live["apps"]}
    assert by_app["com.bumble.app"]["status"] == "completed"
    assert by_app["com.badoo.mobile"]["status"] == "failed"
    assert "offline" in by_app["com.badoo.mobile"]["reason"]


def test_next_job_after_keeps_workflow_session():
    from backend.dating_run import next_job_after

    job = {
        "dating_run": True,
        "status": "completed",
        "device_id": "android_x",
        "run_id": "wfs_abc",
        "workflow_id": "wf_1",
        "schedule_id": "wf_1",
        "workflow_session_id": "wfs_abc",
        "workflow_name": "Free Apps",
        "run_queue": ["com.badoo.mobile"],
        "run_count": 0,
        "run_counts": {"com.badoo.mobile": 5},
        "dry_run": False,
    }
    nxt = next_job_after(job)
    assert nxt is not None
    assert nxt["workflow_session_id"] == "wfs_abc"
    assert nxt["workflow_id"] == "wf_1"
    assert nxt["workflow_name"] == "Free Apps"
    assert nxt["run_id"] == "wfs_abc"
    assert nxt["dating_app"] == "com.badoo.mobile"
