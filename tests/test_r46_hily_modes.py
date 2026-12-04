"""r46: Hily "Likes only" / "Message + likes" — Finder likes, Likes-sent
envelopes, per-mode max likes, no LLM, never Crush / paid / Discover."""

from __future__ import annotations

import sys
import types
from pathlib import Path
from typing import Any, Dict

import pytest

from backend import cloud_agent as ca
from backend import dating_run
from backend.dating_schedule import build_like_caps, build_modes, build_queue, normalize
from backend.hily_fixed_run import (
    FINDER_TAB_XY,
    likes_to_do,
    parse_hily_instruction,
    plan_hily_fixed_run,
)

FIX = Path(__file__).parent / "fixtures" / "dm"
FINDER = (FIX / "hily_finder.xml").read_text(encoding="utf-8")
LIKES_SENT = (FIX / "hily_likes_sent.xml").read_text(encoding="utf-8")
MBM = (FIX / "hily_mbm_shann.xml").read_text(encoding="utf-8")
MBM_TYPED = (FIX / "hily_mbm_typed.xml").read_text(encoding="utf-8")
CHATS = (FIX / "hily_chats.xml").read_text(encoding="utf-8")
LIKES_SENT_EMPTY = "\n".join(
    ln for ln in LIKES_SENT.splitlines() if "chat_request" not in ln
)
PAYWALL = (
    '<hierarchy packages="com.hily.app"><w p="com.hily.app">'
    '<n t="Upgrade to Premium" xy="540,900"/>'
    '<n t="Continue" c="1" xy="540,1800"/></w></hierarchy>'
)
CRUSH_XY = (540, 1959)
DISCOVER_XY = (540, 2190)


def _xy(a):
    return (a.get("x"), a.get("y"))


_TEST_OPENERS = {
    "version": 1,
    "opener_mode": "templates",
    "templates": [
        {
            "id": "t1",
            "text": "hey how are you",
            "enabled": True,
            "time_bucket": "any",
        }
    ],
}


def _run(inst, trees, st=None):
    st = {} if st is None else st
    # Planner requires an enabled saved opener library for the message phase.
    st.setdefault("opener_library", dict(_TEST_OPENERS))
    out = []
    for t in trees:
        # Fixture MBM trees expect "hey how are you". Live runs pick from the
        # opener library; re-stick each step so these regression flows stay
        # stable while sticky/clear still run for real.
        hr = st.setdefault(
            "hily_run",
            {
                "likes": 0,
                "sent": 0,
                "phase": "message" if "message" in inst else "likes",
            },
        )
        if "message" in inst and hr.get("phase") == "message":
            fc = hr.setdefault("fc", {})
            fc.setdefault("opener_library", dict(_TEST_OPENERS))
            bulk = fc.setdefault("bulk_message_new", {"done": 0, "typed": False})
            bulk["text"] = "hey how are you"
        a = plan_hily_fixed_run(inst, t, [], state=st)
        out.append(a)
    return out, st


# ---- instructions / modes / caps ------------------------------------------


def test_parse_instruction():
    assert parse_hily_instruction("fixed hily likes 40") == (0, 40)
    assert parse_hily_instruction("fixed hily message 5 likes 30") == (5, 30)
    # messages=0 + likes>0 is a valid message_likes plan (likes-only via this mode)
    assert parse_hily_instruction("fixed hily message 0 likes 20") == (0, 20)
    # messages capped at 5; likes never below messages
    assert parse_hily_instruction("fixed hily message 9 likes 2") == (5, 5)
    assert parse_hily_instruction("send 5 first contact messages on hily") is None


def test_likes_to_do_formula():
    # Mac: Messages=5, Max likes=15 → 5 msgs + 10 Finder hearts
    assert likes_to_do(5, 15) == 10
    assert likes_to_do(5, 5) == 0
    assert likes_to_do(0, 15) == 15
    assert likes_to_do(3, 2) == 0  # max_likes floored to msgs at parse time


def test_message_likes_zero_messages_skips_to_likes():
    """messages=0 likes>0: skip message phase, go straight to Finder likes."""
    acts, st = _run(
        "fixed hily message 0 likes 2",
        [CHATS] + [FINDER] * 5,
    )
    steps = [a.get("fastpath_step", "") for a in acts if a]
    assert not any(s.startswith("hily_fixed_fc_") for s in steps)
    assert "hily_run_fixed_like_swipe" in steps
    assert st["hily_run"].get("phase") in ("likes", "finished")
    assert int(st["hily_run"].get("sent") or 0) == 0
    assert int(st["hily_run"].get("likes") or 0) == 2
    done = [a for a in acts if a and a.get("action") == "done"]
    assert done
    reason = done[-1].get("reason") or ""
    assert "sent 0/0" in reason
    assert "2/2 Finder likes" in reason
    for a in acts:
        assert a.get("action") != "type"
        assert _xy(a) not in (CRUSH_XY, DISCOVER_XY)


def test_message_likes_zero_messages_from_message_phase_state():
    """Even if prior state left phase=message, msgs=0 must not open Likes sent."""
    st = {
        "hily_run": {
            "likes": 0,
            "sent": 0,
            "phase": "message",
            "fc": {"bulk_message_new": {"done": 0, "typed": False}},
        }
    }
    a = plan_hily_fixed_run("fixed hily message 0 likes 2", FINDER, [], state=st)
    # Skip messaging → likes phase on Finder (heart tap or deck wait).
    assert a["action"] in ("press_button", "wait", "tap")
    assert not str(a.get("fastpath_step") or "").startswith("hily_fixed_fc_")
    assert st["hily_run"]["phase"] == "likes"
    assert st["hily_run"].get("messages_complete") is True
    assert st["hily_run"].get("msg_end") == "sent 0/0"


def test_modes_and_like_caps_per_mode():
    assert dating_run.clean_modes(
        {"hily": "likes", "com.taggedapp": "message", "bumble": "likes"}
    ) == {"com.hily.app": "likes", "com.taggedapp": "message"}
    assert dating_run.clean_modes({"hily": "swipe"}) == {}
    caps = dating_run.clean_like_caps(
        {
            "hily:likes": "40",
            "com.hily.app:message_likes": 900,
            "bumble:likes": 3,
            "hily:bogus": 5,
            "hily:likes2": "x",
        }
    )
    assert caps == {"com.hily.app:likes": 40, "com.hily.app:message_likes": 500}
    inst = dating_run.instruction_for
    assert (
        inst("com.hily.app", None, None, {"com.hily.app": "likes"}, caps)
        == "fixed hily likes 40"
    )
    assert (
        inst("com.hily.app", None, {"com.hily.app": 3}, None, caps)
        == "fixed hily message 3 likes 500"
    )
    # messages=0 + likes>0 via message_likes
    assert (
        inst(
            "com.hily.app",
            0,
            counts={"com.hily.app": 0},
            modes={"com.hily.app": "message_likes"},
            like_caps={"com.hily.app:message_likes": 20},
        )
        == "fixed hily message 0 likes 20"
    )
    mode, msgs, likes = dating_run.hily_plan(
        0,
        counts={"com.hily.app": 0},
        modes={"com.hily.app": "message_likes"},
        like_caps={"com.hily.app:message_likes": 20},
    )
    assert (mode, msgs, likes) == ("message_likes", 0, 20)
    assert dating_run.clean_counts({"com.hily.app": 0}) == {"com.hily.app": 0}
    assert dating_run.run_count("com.hily.app", 0, {"com.hily.app": 0}) == 0
    # default mode = Message + likes, default 30 likes, 5 messages
    assert inst("com.hily.app", None) == "fixed hily message 5 likes 30"


def test_build_job_carries_caps_wall_and_next_app():
    j = dating_run.build_job(
        device_id="d",
        queue=["com.hily.app", "com.bumble.app"],
        count=None,
        dry_run=False,
        modes={"com.hily.app": "likes"},
        like_caps={"com.hily.app:likes": 100},
    )
    assert j["instruction"] == "fixed hily likes 100"
    assert j["run_like_caps"] == {"com.hily.app:likes": 100}
    assert j["max_steps"] >= 200 and 600 < j["wall_s"] <= 3600
    assert "com.hily.app#like" not in j["run_queue"]
    j["status"] = "completed"
    nxt = dating_run.next_job_after(j)
    assert nxt["dating_app"] == "com.bumble.app"
    assert nxt["run_like_caps"] == {"com.hily.app:likes": 100}


def test_step_worker_uses_job_wall_for_long_hily_runs():
    import time

    from backend import step_worker as sw

    now = int(time.time())
    job = {"started_at": now - 900, "state": {"last_ui_progress_at": now, "steps": 3}}
    assert sw.enforce_job_wall_clock(dict(job)) is not None  # default 600s
    job["wall_s"] = 1500
    assert sw.enforce_job_wall_clock(dict(job)) is None
    job["wall_s"] = 99999  # bounded at 1h
    job["started_at"] = now - 3700
    assert sw.enforce_job_wall_clock(dict(job)) is not None


def test_schedule_keeps_hily_mode_and_likes():
    s = normalize(
        {
            "time": "09:00",
            "device_id": "phone1",
            "items": [
                {"app": "hily", "runs": 1, "count": 9, "mode": "likes", "likes": 45},
                {"app": "tagged", "runs": 1, "count": 3, "mode": "message"},
            ],
        }
    )
    hy = s["items"][0]
    assert hy == {
        "app": "com.hily.app",
        "runs": 1,
        "count": 5,
        "mode": "likes",
        "likes": 45,
    }
    assert build_modes(s) == {"com.hily.app": "likes", "com.taggedapp": "message"}
    assert build_like_caps(s) == {"com.hily.app:likes": 45}
    q, _ = build_queue(s)
    assert q == ["com.hily.app", "com.taggedapp"]
    d = normalize(
        {
            "time": "09:00",
            "device_id": "phone1",
            "items": [{"app": "hily", "runs": 1, "count": 2}],
        }
    )
    assert d["items"][0]["mode"] == "message_likes" and d["items"][0]["likes"] == 30

    zero_msgs = normalize(
        {
            "time": "10:00",
            "device_id": "phone1",
            "items": [
                {
                    "app": "com.hily.app",
                    "runs": 1,
                    "count": 0,
                    "mode": "message_likes",
                    "likes": 20,
                },
            ],
        }
    )
    assert zero_msgs["items"][0]["count"] == 0
    assert zero_msgs["items"][0]["likes"] == 20
    q, counts = build_queue(zero_msgs)
    assert counts["com.hily.app"] == 0
    assert q == ["com.hily.app"]


# ---- planner ---------------------------------------------------------------


# Nav bar up, no deck / chat / composer readable — the state the live run
# (25 Nov 00:52) was stuck in: the Finder tab tap landed but the deck
# never appeared, and the planner re-tapped the tab every cycle.
NAV_ONLY = (
    '<hierarchy packages="com.hily.app"><w p="com.hily.app">'
    '<n i="bottomNavTab_1" d="Finder" c="1" xy="142,2190" b="60,2140,220,2240"/>'
    '<n i="bottomNavTab_4" d="Activity" c="1" xy="740,2190" b="660,2140,820,2240"/>'
    "</w></hierarchy>"
)


def test_finder_recovery_ladder_waits_then_fails_honestly():
    # Live 25 Nov 00:52: Finder tab tapped 3x, deck never came, executor
    # stopped the run ("Fixed swipe stuck ... not on deck"). Recovery is
    # now a bounded ladder — deck wait, tab, wait, Back, tab, wait, ... —
    # then an honest fail naming the screen. The executor's same-decision
    # guard (ca._planner_decision_key, x3) must never fire on it.
    acts, st = _run("fixed hily likes 3", [NAV_ONLY] * 12)
    steps = [a["fastpath_step"] for a in acts]
    assert steps[0] == "hily_run_deck_wait"  # wait for the deck, not a blind tap
    assert steps[1] == "hily_run_finder_tab" and _xy(acts[1]) == (142, 2190)
    assert steps[2] == "hily_run_finder_wait"
    assert steps[3] == "hily_run_finder_back"
    assert steps[4] == "hily_run_finder_tab"
    assert acts[-1]["action"] == "fail"
    assert "could not get back to Finder" in (acts[-1].get("reason") or "")
    assert "deck never appeared" in (acts[-1].get("reason") or "")
    for a in acts:
        assert _xy(a) not in (CRUSH_XY, DISCOVER_XY)
        assert a.get("llm_provider") is None
    # Same-decision guard simulation: no decision key repeats 3x in a row.
    keys = [ca._planner_decision_key(a) for a in acts]
    for i in range(len(keys) - 2):
        assert not (
            keys[i] and keys[i] == keys[i + 1] == keys[i + 2]
        ), f"guard would fire at {i}: {keys[i]}"


def test_likes_only_finder_hearts_then_done_never_crush():
    acts, st = _run("fixed hily likes 3", [CHATS] + [FINDER] * 5)
    assert acts[0]["fastpath_step"] == "hily_run_finder_tab"  # Finder, not Discover
    assert _xy(acts[0]) == (142, 2190)
    likes = [a for a in acts if a["fastpath_step"] == "hily_run_fixed_like_swipe"]
    assert len(likes) == 3 and all(_xy(a) == (750, 1959) for a in likes)
    assert acts[4]["action"] == "done" and "3/3 Finder likes" in acts[4]["reason"]
    for a in acts:
        assert _xy(a) not in (CRUSH_XY, DISCOVER_XY)
        assert a["action"] != "type"
        assert a.get("llm_provider") is None


def test_message_and_likes_full_cycle():
    # Messages from Likes sent first, then likes_to_do Finder hearts
    # (2 msgs, max 4 → 2 hearts). Message "done" must not end the job early.
    trees = [
        FINDER,  # → Activity
        LIKES_SENT,
        MBM,
        MBM_TYPED,  # envelope → type → send 1
        LIKES_SENT,
        LIKES_SENT,
        MBM,
        MBM_TYPED,  # confirm 1, envelope, type, send 2
        LIKES_SENT,  # confirm 2 → message done → likes phase
        FINDER,
        FINDER,  # heart 1 (await), heart 2
        FINDER,  # confirm heart 2 → done
    ]
    acts, st = _run("fixed hily message 2 likes 4", trees)
    steps = [a["fastpath_step"] for a in acts]
    assert steps[0] == "hily_fixed_fc_activity" and _xy(acts[0]) == (740, 2190)
    assert steps[1] == "hily_fixed_fc_open_request" and _xy(acts[1]) == (445, 925)
    typed = [a for a in acts if a["action"] == "type"]
    assert len(typed) == 2 and all(a["text"] == "hey how are you" for a in typed)
    assert steps.count("hily_fixed_fc_send") == 2
    assert st["hily_run"]["sent"] == 2
    hearts = [a for a in acts if a["fastpath_step"] == "hily_run_fixed_like_swipe"]
    assert len(hearts) == 2 and all(_xy(a) == (750, 1959) for a in hearts)
    assert st["hily_run"]["likes"] == 2
    assert acts[-1]["action"] == "done"
    assert "sent 2/2" in acts[-1]["reason"] and "2/2 Finder likes" in acts[-1]["reason"]
    for a in acts:
        assert _xy(a) not in (CRUSH_XY, DISCOVER_XY)
        assert a["planner"] == "hily_fixed_run" and a.get("_no_llm_handoff")


def test_message_likes_counters_5_15_5_5_0_15():
    """Mac: 5/15 → 5 msgs + 10 likes; 5/5 → 0 likes; 0/15 → 15 likes."""
    assert likes_to_do(5, 15) == 10
    assert likes_to_do(5, 5) == 0
    assert likes_to_do(0, 15) == 15

    # 5/5: after messages, no Finder likes — done without hearts
    st55 = {
        "hily_run": {
            "likes": 0,
            "sent": 5,
            "phase": "message",
            "fc": {"bulk_message_new": {"done": 5, "typed": False}},
        }
    }
    a55 = plan_hily_fixed_run(
        "fixed hily message 5 likes 5", LIKES_SENT_EMPTY, [], state=st55
    )
    assert a55["action"] == "done"
    assert st55["hily_run"]["phase"] == "finished"
    assert "0/0 Finder likes" in a55["reason"] or "0/0" in a55["reason"]
    assert not a55["fastpath_step"].startswith("hily_run_fixed_like")

    # 5/15: message done with hearts remaining → enter likes (not job done)
    st515 = {
        "hily_run": {
            "likes": 0,
            "sent": 5,
            "phase": "message",
            "fc": {"bulk_message_new": {"done": 5, "typed": False}},
        }
    }
    a515 = plan_hily_fixed_run("fixed hily message 5 likes 15", FINDER, [], state=st515)
    assert st515["hily_run"]["phase"] == "likes"
    assert a515["action"] != "done"
    assert a515["fastpath_step"] == "hily_run_fixed_like_swipe"
    # Drive 10 Finder hearts to completion
    acts, st = _run(
        "fixed hily message 5 likes 15",
        [FINDER] * 12,
        st={
            "hily_run": {
                "likes": 0,
                "sent": 5,
                "phase": "likes",
                "msg_end": "sent 5/5",
            }
        },
    )
    hearts = [a for a in acts if a.get("fastpath_step") == "hily_run_fixed_like_swipe"]
    assert len(hearts) == 10
    assert st["hily_run"]["likes"] == 10
    assert acts[-1]["action"] == "done" and "10/10 Finder likes" in acts[-1]["reason"]

    # 0/15: likes-only instruction
    acts0, st0 = _run("fixed hily likes 15", [FINDER] * 17)
    hearts0 = [
        a for a in acts0 if a.get("fastpath_step") == "hily_run_fixed_like_swipe"
    ]
    assert len(hearts0) == 15 and st0["hily_run"]["likes"] == 15
    assert acts0[-1]["action"] == "done"


def test_no_envelopes_left_still_runs_remaining_likes():
    st = {
        "opener_library": dict(_TEST_OPENERS),
        "hily_run": {
            "likes": 0,
            "sent": 1,
            "phase": "message",
            "fc": {
                "opener_library": dict(_TEST_OPENERS),
                "bulk_message_new": {
                    "done": 1,
                    "_ls_tapped": True,
                    "_ls_scrolls": 4,
                },
            },
        },
    }
    # Empty Likes sent ends the message phase; remaining hearts still run.
    a = plan_hily_fixed_run(
        "fixed hily message 2 likes 5", LIKES_SENT_EMPTY, [], state=st
    )
    assert "no more Likes-sent envelopes" in st["hily_run"]["msg_end"]
    # likes_to_do(2, 5) = 3 — do not finish the job on message done
    assert st["hily_run"]["phase"] == "likes"
    assert a["action"] != "done"
    # Off Finder (still on Activity / Likes sent) → Finder tab, not job done
    assert a["fastpath_step"] in (
        "hily_run_finder_tab",
        "hily_run_finder_tab_xy",
        "hily_run_likes_sent_to_finder",
        "hily_run_fixed_like_swipe",
    )
    a2 = plan_hily_fixed_run("fixed hily message 2 likes 5", FINDER, [], state=st)
    assert a2["fastpath_step"] == "hily_run_fixed_like_swipe"


def test_paywall_closed_with_back():
    a = plan_hily_fixed_run("fixed hily likes 5", PAYWALL, [], state={})
    assert a["action"] == "press_button" and a["button"] == "back"


def test_dry_run_taps_nothing():
    a = plan_hily_fixed_run(
        "fixed hily message 5 likes 30", FINDER, [], state={}, dry_run=True
    )
    assert a["action"] == "done" and a["dry_run_verified"]


def test_lost_off_finder_fails_cleanly():
    blank = '<hierarchy packages="com.hily.app"><w p="com.hily.app"><n t="?" xy="1,1"/></w></hierarchy>'
    acts, _ = _run("fixed hily likes 5", [blank] * 12)
    assert acts[-1]["action"] == "fail"
    assert all(_xy(a) not in (CRUSH_XY, DISCOVER_XY) for a in acts)


def test_cloud_agent_routes_hily_without_llm():
    st: Dict[str, Any] = {}
    a = ca.plan_next_action(
        "fixed hily likes 3", FINDER, [], package="com.hily.app", agent_state=st
    )
    assert a["planner"] == "hily_fixed_run" and _xy(a) == (750, 1959)
    assert ca._fixed_swipe_run("fixed hily message 5 likes 30", {})
    assert ca._is_fixed_swipe_action(a)
    st2: Dict[str, Any] = {
        "opener_library": dict(_TEST_OPENERS),
        "hily_run": {
            "likes": 2,
            "sent": 0,
            "phase": "message",
            "fc": {
                "opener_library": dict(_TEST_OPENERS),
                "bulk_message_new": {
                    "done": 0,
                    "typed": False,
                    "text": "hey how are you",
                },
            },
        },
    }
    t = ca.plan_next_action(
        "fixed hily message 2 likes 4", MBM, [], package="com.hily.app", agent_state=st2
    )
    assert t["action"] == "type" and t["text"] == "hey how are you"
    # Nested fc pick is promoted onto the job state
    assert (
        st2.get("last_opener_template_id")
        or st2["hily_run"]["fc"]["bulk_message_new"].get("text") == "hey how are you"
    )


# ---- API -------------------------------------------------------------------


@pytest.fixture
def client(monkeypatch):
    from fastapi.testclient import TestClient

    from backend import main as main_mod

    jobs: Dict[str, Dict[str, Any]] = {}
    settings: Dict[Any, Any] = {}
    storage = types.ModuleType("storage")
    storage.put_job = lambda j: jobs.__setitem__(j["job_id"], dict(j))
    storage.get_job = lambda jid: jobs.get(jid)
    storage.list_recent_jobs = lambda limit=40: list(jobs.values())[:limit]
    storage.get_user_setting = lambda u, k: settings.get((u, k))
    storage.save_user_setting = lambda u, k, v: settings.__setitem__((u, k), v)
    monkeypatch.setitem(sys.modules, "storage", storage)
    monkeypatch.setitem(sys.modules, "backend.storage", storage)
    push = types.ModuleType("device_push")
    push.device_is_reachable = lambda d: d == "phone1"
    monkeypatch.setitem(sys.modules, "device_push", push)
    monkeypatch.setitem(sys.modules, "backend.device_push", push)
    monkeypatch.setenv("ALLOW_UNAUTHENTICATED", "true")
    monkeypatch.setattr(main_mod, "_kick_job", lambda jid: None)
    monkeypatch.setattr(main_mod, "_save_dating_runtime", lambda *a, **k: None)
    monkeypatch.setattr(main_mod, "_load_dating_runtime", lambda *a, **k: None)
    main_mod.dating_mode_state["running"] = False
    main_mod.dating_mode_state.pop("job_id", None)
    return TestClient(main_mod.app)


def test_run_counts_api_saves_modes_and_like_caps_per_mode(client):
    r = client.post(
        "/api/dating/run-counts",
        json={
            "counts": {"com.hily.app": 4},
            "modes": {"com.hily.app": "likes"},
            "like_caps": {"com.hily.app:likes": 60, "com.hily.app:message_likes": 25},
        },
    )
    assert r.status_code == 200, r.text
    g = client.get("/api/dating/run-counts").json()
    assert g["modes"] == {"com.hily.app": "likes"}
    assert g["like_caps"] == {
        "com.hily.app:likes": 60,
        "com.hily.app:message_likes": 25,
    }
    assert g["counts"]["com.hily.app"] == 4
    # changing the mode keeps both mode maxes
    client.post(
        "/api/dating/run-counts", json={"modes": {"com.hily.app": "message_likes"}}
    )
    g = client.get("/api/dating/run-counts").json()
    assert g["like_caps"]["com.hily.app:likes"] == 60
    r = client.post(
        "/api/dating/start",
        json={"device_id": "phone1", "dry_run": True, "apps": ["com.hily.app"]},
    )
    assert r.status_code == 200, r.text
    assert r.json()["job"]["instruction"] == "fixed hily message 4 likes 25"


# ---- r47: Finder with the card missing from the tree (prod 24 Nov 10:26) ----

BARE = (FIX / "hily_finder_empty_a11y_r47.xml").read_text(encoding="utf-8")


def test_r47_bare_finder_waits_then_likes_with_map_heart():
    from backend.hily_fixed_run import finder_without_card_nodes

    assert finder_without_card_nodes(BARE)
    assert not finder_without_card_nodes(CHATS) and not finder_without_card_nodes(
        LIKES_SENT
    )
    acts, st = _run("fixed hily likes 3", [BARE] * 5)
    assert acts[0]["action"] == "wait"  # card loading — never re-tap the Finder tab
    likes = acts[1:4]
    assert all(a["fastpath_step"] == "hily_run_fixed_like_swipe" for a in likes)
    assert all(_xy(a) == (750, 1959) for a in likes)
    assert acts[4]["action"] == "done" and "3/3" in acts[4]["reason"]
    assert all(_xy(a) not in (CRUSH_XY, DISCOVER_XY, (142, 2190)) for a in acts)


def test_r47_bare_finder_routed_without_llm_or_repeat_stop():
    st: Dict[str, Any] = {}
    a = ca.plan_next_action(
        "fixed hily likes 30", BARE, [], package="com.hily.app", agent_state=st
    )
    assert a["planner"] == "hily_fixed_run" and a["action"] == "wait"
    b = ca.plan_next_action(
        "fixed hily likes 30", BARE, [], package="com.hily.app", agent_state=st
    )
    assert _xy(b) == (750, 1959) and ca._is_fixed_swipe_action(b)
    assert b["fastpath_step"].endswith("_fixed_like_swipe")  # same-tap exempt
