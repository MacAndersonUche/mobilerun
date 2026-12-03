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


def test_resume_failed_requeues_failed_app_with_state_and_remaining_queue():
    s = _sch(
        name="Resume test",
        items=[
            {"app": "com.taggedapp", "runs": 1, "count": 20, "mode": "message"},
            {"app": "co.yellw.yellowapp", "runs": 1, "count": 10},
        ],
    )
    sid = "wf_resume_old"
    s["last_session_id"] = sid
    store = [s]
    failed = {
        "job_id": "task_failed_tagged",
        "run_id": sid,
        "workflow_session_id": sid,
        "workflow_id": s["id"],
        "schedule_id": s["id"],
        "workflow_name": s["name"],
        "status": "failed",
        "device_id": s["device_id"],
        "dating_run": True,
        "dating_app": "com.taggedapp",
        "instruction": "fixed tagged message 20",
        "run_count": 20,
        "run_counts": {"com.taggedapp": 20, "co.yellw.yellowapp": 10},
        "run_modes": {"com.taggedapp": "message"},
        "run_queue": ["co.yellw.yellowapp"],
        "state": {
            "steps": 87,
            "history": ["sent 13", "fail: still in the box"],
            "last_progress_at": 10,
            "last_ui_progress_at": 10,
            "tagged_fixed": {"done": 13, "mode": "message"},
            "opener_library": {
                "version": 1,
                "opener_mode": "templates",
                "templates": [{"id": "t1", "text": "hi", "enabled": True}],
            },
        },
        "opener_library": {
            "version": 1,
            "opener_mode": "templates",
            "templates": [{"id": "t1", "text": "hi", "enabled": True}],
        },
    }
    put = []

    def save(rows):
        store[:] = rows

    res = ds.resume_failed(
        s["id"],
        load=lambda: store,
        save=save,
        recent_jobs=lambda: [failed],
        put_job=put.append,
        reachable=lambda _d: True,
    )
    assert res["result"] == "queued" and put
    resumed = put[0]
    assert resumed["dating_app"] == "com.taggedapp"
    assert resumed["run_queue"] == ["co.yellw.yellowapp"]
    assert resumed["workflow_id"] == s["id"]
    assert resumed["resumed_from_job_id"] == "task_failed_tagged"
    assert resumed["state"]["tagged_fixed"]["done"] == 13
    assert resumed["state"]["steps"] == 0
    assert resumed["state"]["history"][-1] == "fail: still in the box"
    assert store[0]["last_session_id"] == resumed["workflow_session_id"]
    assert resumed["workflow_session_id"] != sid


def test_resume_failed_marks_pending_when_other_run_active():
    s = _sch(name="Resume queued")
    sid = "wf_resume_busy"
    s["last_session_id"] = sid
    store = [s]
    failed = {
        "job_id": "task_failed_bumble",
        "run_id": sid,
        "workflow_session_id": sid,
        "workflow_id": s["id"],
        "status": "failed",
        "device_id": s["device_id"],
        "dating_run": True,
        "dating_app": "com.bumble.app",
        "run_queue": [],
        "state": {"steps": 3},
    }
    res = ds.resume_failed(
        s["id"],
        load=lambda: store,
        save=lambda rows: store.__setitem__(slice(None), rows),
        recent_jobs=lambda: [
            failed,
            {"job_id": "task_live", "status": "running", "device_id": s["device_id"]},
        ],
        put_job=lambda _j: pytest.fail("resume should not queue while active"),
        reachable=lambda _d: True,
    )
    assert res.get("pending") is True
    assert store[0]["pending_run"] is True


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


def test_live_session_failed_job_keeps_partial_message_count_and_reason():
    s = _sch(
        name="Tagged",
        items=[{"app": "com.taggedapp", "runs": 1, "count": 20, "mode": "message"}],
    )
    sid = "wfs_tagged_partial"
    s["last_session_id"] = sid
    jobs = [
        {
            "job_id": "task_tagged_partial",
            "status": "failed",
            "dating_app": "com.taggedapp",
            "workflow_id": s["id"],
            "workflow_session_id": sid,
            "run_id": sid,
            "error": "Tagged message did not send ('Good evening beautiful, hope you're ending the day on a good note' still in the box), stop",
            "state": {"tagged_fixed": {"done": 13, "mode": "message"}},
            "run_modes": {"com.taggedapp": "message"},
        }
    ]
    live = ds.live_session(s, jobs)
    by_app = {a["app"]: a for a in live["apps"]}
    tagged = by_app["com.taggedapp"]
    assert tagged["status"] == "failed"
    assert tagged["progress"]["messages_sent"] == 13
    assert "13 messages" in (tagged["reason"] or "")
    assert "did not send" in (tagged["reason"] or "")


def test_live_session_failed_yubo_keeps_partial_message_count_and_reason():
    s = _sch(name="Yubo", items=[{"app": "co.yellw.yellowapp", "runs": 1, "count": 20}])
    sid = "wfs_yubo_partial"
    s["last_session_id"] = sid
    jobs = [
        {
            "job_id": "task_yubo_partial",
            "status": "failed",
            "dating_app": "co.yellw.yellowapp",
            "workflow_id": s["id"],
            "workflow_session_id": sid,
            "run_id": sid,
            "error": "Task timed out after 900s",
            "state": {"yubo_card": {"sent": 7}},
        }
    ]
    live = ds.live_session(s, jobs)
    by_app = {a["app"]: a for a in live["apps"]}
    yubo = by_app["co.yellw.yellowapp"]
    assert yubo["status"] == "failed"
    assert yubo["progress"]["messages_sent"] == 7
    assert "7 messages" in (yubo["reason"] or "")
    assert "timed out" in (yubo["reason"] or "")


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


def test_best_apps_session_soft_limits_read_time_no_rerun():
    """Existing Best Apps session: derive done+counts from stored results.

    Mirrors owner card after limits: Hily message limit then likes, Boo daily
    limit, Bumble Get CTA fail → overall Completed (not Failed).
    """
    s = _sch(
        name="Best Apps",
        run_mode="manual",
        items=[
            {"app": "co.hinge.app", "runs": 1, "count": 2},
            {
                "app": "com.hily.app",
                "runs": 1,
                "count": 5,
                "mode": "message_likes",
                "likes": 30,
            },
            {
                "app": "enterprises.dating.boo",
                "runs": 1,
                "count": 4,
                "mode": "message_likes",
                "likes": 4,
            },
            {"app": "com.bumble.app", "runs": 1, "count": 30},
        ],
    )
    sid = "wfs_best_apps_past"
    s["last_session_id"] = sid
    jobs = [
        {
            "job_id": "task_hinge",
            "status": "completed",
            "dating_app": "co.hinge.app",
            "workflow_id": s["id"],
            "workflow_session_id": sid,
            "run_id": sid,
            "result": "Hinge first-contact finished 2/2 (hinge_fixed)",
            "state": {"hinge_fixed": {"sent": 2}},
        },
        {
            "job_id": "task_hily",
            "status": "completed",
            "dating_app": "com.hily.app",
            "workflow_id": s["id"],
            "workflow_session_id": sid,
            "run_id": sid,
            # First N/M is messages 0/5 — old UI wrongly showed Hily 0/5 done
            "result": (
                "Hily Message + likes finished - sent 0/5 — message limit "
                "reached, switched to likes, 12/25 Finder likes "
                "(hily_fixed_run_no_llm_handoff) · p50=900ms p95=1100ms"
            ),
            "state": {
                "hily_run": {
                    "sent": 0,
                    "likes": 12,
                    "msg_end": ("sent 0/5 — message limit reached, switched to likes"),
                    "phase": "finished",
                    "messages_complete": True,
                }
            },
        },
        {
            "job_id": "task_boo",
            "status": "completed",
            "dating_app": "enterprises.dating.boo",
            "workflow_id": s["id"],
            "workflow_session_id": sid,
            "run_id": sid,
            "result": "Boo Message + likes: 0/4 likes, sent 0/4 — daily limit reached",
            "state": {
                "boo_run": {
                    "likes": 0,
                    "msg_sent": 0,
                    "_daily_limit": True,
                }
            },
        },
        {
            "job_id": "task_bumble",
            "status": "failed",
            "dating_app": "com.bumble.app",
            "workflow_id": s["id"],
            "workflow_session_id": sid,
            "run_id": sid,
            # Past runs failed on Get CTA; like count lives on bulk_swipe
            "error": (
                "Bumble fixed swipe aborted: paid wording (Get CTA) — no tap "
                "(bumble_fixed)"
            ),
            "state": {
                "bulk_swipe": {"done": 9, "target": 30},
                "live_likes_done": 9,
            },
        },
    ]
    live = ds.live_session(s, jobs)
    assert live["status"] == "completed", live
    by_app = {a["app"]: a for a in live["apps"]}

    hily = by_app["com.hily.app"]
    assert hily["status"] == "completed"
    assert hily["progress"]["messages_sent"] == 0
    assert hily["progress"]["swipes"] == 12
    assert "message limit" in (hily["reason"] or "").lower()
    # Prefer N/M likes from result text when present (never the cap alone).
    assert "12/25 likes" in (hily["reason"] or "") or "12 likes" in (
        hily["reason"] or ""
    )
    assert hily["stopped_reason"] == "message_limit"

    boo = by_app["enterprises.dating.boo"]
    assert boo["status"] == "completed"
    assert "daily limit" in (boo["reason"] or "").lower()
    assert boo["stopped_reason"] == "daily_limit"
    assert boo["progress"]["swipes"] == 0
    assert "0/4 likes" in (boo["reason"] or "") or "0 likes" in (boo["reason"] or "")
    assert "4 likes" not in (boo["reason"] or "").replace("0/4 likes", "")

    bumble = by_app["com.bumble.app"]
    assert bumble["status"] == "completed"
    assert bumble["progress"]["swipes"] == 9
    assert "out of likes" in (bumble["reason"] or "").lower()
    assert bumble["stopped_reason"] == "out_of_likes"
    assert "9 likes" in (bumble["reason"] or "")


def test_normalize_job_outcome_hily_from_result_text_alone():
    """When nest state is thin, still parse switched-to-likes result text."""
    job = {
        "status": "completed",
        "dating_app": "com.hily.app",
        "result": (
            "Hily Message + likes finished - sent 0/5 — message limit "
            "reached, switched to likes, 12/25 Finder likes"
        ),
        "state": {},
    }
    out = ds.normalize_job_outcome(job)
    assert out["status"] == "completed"
    assert out["progress"]["messages_sent"] == 0
    assert out["progress"]["swipes"] == 12
    assert out["soft_limit"] == "message limit reached"


def test_parse_counts_zero_of_cap_likes_not_denominator():
    """``0/20 likes`` must parse as 0 sent, never the cap 20."""
    msgs, likes = ds._parse_counts_from_text(
        "Boo message_likes: 0/20 likes, sent 0/1 — daily limit reached "
        "(boo_fixed_run) · p50=2255ms p95=4079ms"
    )
    assert msgs == 0
    assert likes == 0

    job = {
        "status": "completed",
        "dating_app": "enterprises.dating.boo",
        "result": (
            "Boo message_likes: 0/20 likes, sent 0/1 — daily limit reached "
            "(boo_fixed_run) · p50=2255ms p95=4079ms"
        ),
        "state": {"boo_run": {"likes": 0, "msg_sent": 0, "_daily_limit": True}},
    }
    out = ds.normalize_job_outcome(job)
    assert out["progress"]["swipes"] == 0
    assert out["progress"]["messages_sent"] == 0
    assert out["stopped_reason"] == "daily_limit"
    assert "0/20 likes" in out["reason"]
    assert "20 likes" not in out["reason"].replace("0/20 likes", "")


def test_next_job_after_keeps_workflow_session():
    from backend.dating_run import next_job_after

    lib = {
        "version": 1,
        "templates": [
            {"id": "m1", "text": "mac workflow line", "bucket": "any", "enabled": True}
        ],
    }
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
        "user_id": "mac@example.com",
        "owner": "mac@example.com",
        "opener_library": lib,
        "state": {"opener_library": lib},
    }
    nxt = next_job_after(job)
    assert nxt is not None
    assert nxt["workflow_session_id"] == "wfs_abc"
    assert nxt["workflow_id"] == "wf_1"
    assert nxt["workflow_name"] == "Free Apps"
    assert nxt["run_id"] == "wfs_abc"
    assert nxt["dating_app"] == "com.badoo.mobile"
    assert nxt["user_id"] == "mac@example.com"
    assert nxt["opener_library"]["templates"][0]["text"] == "mac workflow line"


def test_queue_workflow_job_stamps_owner_and_opener_library(monkeypatch):
    import backend.dating_schedule as ds
    import backend.storage as storage_mod

    saved = {
        "version": 1,
        "templates": [
            {"id": "m1", "text": "mac schedule line", "bucket": "any", "enabled": True}
        ],
    }
    monkeypatch.setattr(
        storage_mod,
        "get_user_setting",
        lambda uid, name: saved if name == "dating_openers" else None,
    )
    put = []
    s = {
        "id": "wf_1",
        "name": "Free Apps",
        "owner": "mac@example.com",
        "device_id": "android_x",
        "items": [{"app": "co.hinge.app", "runs": 1, "count": 3}],
        "run_mode": "manual",
        "enabled": True,
    }
    res = ds.queue_workflow_job(
        s,
        put_job=put.append,
        recent_jobs=lambda: [],
        reachable=lambda _d: True,
    )
    assert res.get("result") == "queued"
    assert len(put) == 1
    job = put[0]
    assert job["user_id"] == "mac@example.com"
    assert job["owner"] == "mac@example.com"
    assert job["opener_library"]["templates"][0]["text"] == "mac schedule line"
    assert job["state"]["opener_library"]["templates"][0]["text"] == "mac schedule line"
