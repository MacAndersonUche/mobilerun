"""Boo must never open_app while already FG (live task_1123b443ebc553ae).

Sequence that failed after PR #164:
  Opened Boo → tap free like → paid_popup_guard Back (pkg still Boo)
  → boo_fixed_run returned open_app ×3 → exec_handoff refuse ×3
  → Fixed swipe stuck: same step ×3 (open_app|open boo)
"""

from __future__ import annotations

from pathlib import Path

from backend.boo_fixed_run import (
    PKG,
    boo_in_foreground,
    boo_on_deck,
    plan_boo_fixed_run,
)
from backend.cloud_agent import (
    _fg_matches_open_target,
    _planner_decision_key,
    plan_next_action,
)
from backend.paid_popup import paid_popup_action

FIX = Path(__file__).resolve().parent / "fixtures" / "dm"
DECK = (FIX / "boo_live_deck_dm_icon.xml").read_text(encoding="utf-8")
UPSSELL = (FIX / "boo_infinity_midswipe_upsell.xml").read_text(encoding="utf-8")

INST = "fixed boo message_likes messages 0 likes 10"


def _post_back_boo_no_packages() -> str:
    """Boo still FG after paid_popup Back, but hierarchy omits packages=.

    Mimics the live failure where UsageStats/tree_info.package was Boo while
    the compact tree lost the packages= attribute — boo_fixed_run's old
    ``PKG not in _pkg(tree)`` then emitted open_app.
    """
    return """
    <hierarchy windows="1" nodes="6" empty="false" mode="compact">
      <w id="active" t="active" p="enterprises.dating.boo" f="1">
        <n d="Boo" xy="540,148" b="482,103,598,194"/>
        <n t="Amy" xy="120,1631" b="53,1594,187,1668"/>
        <n t="Female 27" xy="116,1872" b="74,1854,159,1891"/>
        <n d="Close" cls="Button" c="1" xy="78,141" b="40,100,120,190"/>
      </w>
    </hierarchy>
    """


def _post_back_boo_unrecognized() -> str:
    """Boo FG with packages= but not recognized as discovery deck."""
    return """
    <hierarchy windows="1" nodes="5" empty="false" mode="compact"
     packages="enterprises.dating.boo">
      <w id="active" t="active" p="enterprises.dating.boo" f="1">
        <n d="Boo" xy="540,200" b="400,100,680,300"/>
        <n t="Something went wrong" xy="540,900" b="100,850,980,950"/>
        <n d="Close" cls="Button" c="1" xy="78,141" b="40,100,120,190"/>
      </w>
    </hierarchy>
    """


def test_boo_in_foreground_from_window_p_and_package_hint():
    tree = _post_back_boo_no_packages()
    # packages= absent — old _pkg returned ""
    assert 'packages="' not in tree or 'packages=""' in tree
    assert boo_in_foreground(tree)
    assert boo_in_foreground("<hierarchy/>", package=PKG, state={"fg_package": PKG})
    assert not boo_in_foreground(
        '<hierarchy packages="com.sec.android.app.launcher"/>',
        package="com.sec.android.app.launcher",
    )


def test_live_sequence_paid_popup_back_never_open_app():
    """Exact live sequence: Open → like → paid Back → recover, never open_app."""
    st: dict = {}
    hist = ["job-start back-to-root"]

    # 1) Open / first deck like
    a1 = plan_boo_fixed_run(INST, DECK, hist, state=st, dry_run=False, package=PKG)
    assert a1 is not None
    assert a1["action"] == "tap"
    assert a1.get("fastpath_step") == "boo_like_swipe"
    hist.append(
        f"Opened Boo[{PKG}] — Open Boo (boo_fixed_run)"
        if "Opened Boo" not in " ".join(hist)
        else f"tap({a1['x']},{a1['y']}) — {a1.get('reason')}"
    )
    # Simulate open then like (state after like tap awaiting)
    st = {"boo_run": dict(st.get("boo_run") or {}), "fg_package": PKG}
    st["boo_run"].update(
        {
            "likes": 0,
            "phase": "likes",
            "awaiting": True,
            "sig": "Amy",
            "recover": 0,
        }
    )
    hist = [
        "job-start back-to-root",
        f"Opened Boo[{PKG}] — Open Boo (boo_fixed_run)",
        f"tap(749,2030) — Boo free like 1/10 (boo_fixed_run)",
    ]

    # 2) Mid-swipe paid popup → Close/Back (never tap Continue/Buy/Upgrade CTAs)
    pop = paid_popup_action(UPSSELL, planner="paid_popup_guard", state=st)
    assert pop is not None
    assert pop["action"] in ("tap", "press_button")
    assert pop.get("fastpath_step") in ("paid_popup_close", "paid_popup_back")
    # Reason text documents the policy ("never Continue/Buy/Upgrade") — the
    # action itself must be close/back, not a purchase CTA coordinate.
    hist.append(
        "Went back (GLOBAL_ACTION_BACK) — Paid popup — Back "
        "(never Continue/Buy/Upgrade) (paid_popup_guard)"
        if pop["action"] == "press_button"
        else f"tap({pop.get('x')},{pop.get('y')}) — {pop.get('reason')}"
    )
    assert st["boo_run"].get("awaiting") is False
    assert int(st["boo_run"].get("unverified") or 0) >= 1

    # 3a) If Back landed back on a readable deck → resume liking (ideal).
    # 3b) If tree omits packages= / is not on_deck → in-app recover, never open_app.
    tree_deckish = _post_back_boo_no_packages()
    acts = []
    for _ in range(3):
        act = plan_boo_fixed_run(
            INST,
            tree_deckish,
            hist,
            state=st,
            dry_run=False,
            package=PKG,  # cloud_agent FG hint
        )
        assert act is not None
        acts.append(act)
        assert act["action"] != "open_app", f"must not open_app while FG=Boo; got {act}"
        assert act.get("fastpath_step") != "boo_open"
        hist.append(f"{act['action']} — {act.get('reason')}")

    kinds = {a["action"] for a in acts}
    assert kinds & {"tap", "wait", "press_button"}
    assert all(a.get("planner") == "boo_fixed_run" for a in acts)

    # Force the unrecognized post-Back screen (live stuck path) — still no open_app.
    tree_bad = _post_back_boo_unrecognized()
    assert not boo_on_deck(tree_bad)
    st["boo_run"]["settle_n"] = 5  # splash settle exhausted
    st["boo_run"]["recover"] = 0
    recover_acts = []
    for _ in range(4):
        act = plan_boo_fixed_run(
            INST, tree_bad, hist, state=st, dry_run=False, package=PKG
        )
        assert act is not None
        assert act["action"] != "open_app"
        assert act.get("fastpath_step") != "boo_open"
        recover_acts.append(act)
        hist.append(f"{act['action']} — {act.get('reason')}")
        st["boo_run"]["settle_n"] = 5
    # In-app: interrupt Close and/or recover ladder (Match/wait/Back) — never open_app.
    # Live bug had recover=5 with open_app; we only require no open_app + in-app acts.
    assert all(a["action"] in ("tap", "wait", "press_button") for a in recover_acts)
    assert any(
        "close" in (a.get("fastpath_step") or "").lower()
        or "recover" in (a.get("fastpath_step") or "").lower()
        or a.get("_ignore_same_decision")
        or a["action"] in ("tap", "press_button", "wait")
        for a in recover_acts
    )


def test_unrecognized_boo_screen_uses_match_tab_not_open_app():
    tree = _post_back_boo_unrecognized()
    assert not boo_on_deck(tree)
    st = {
        "boo_run": {
            "likes": 0,
            "phase": "likes",
            "awaiting": False,
            "sig": "Amy",
            "unverified": 1,
            "recover": 0,
            # settle_n>=5 so _recent_open's settle window is done → deck ladder
            "settle_n": 5,
        },
        "fg_package": PKG,
    }
    hist = [
        f"Opened Boo[{PKG}]",
        "tap(749,2030) — Boo free like 1/10",
        "Went back — Paid popup — Back (paid_popup_guard)",
    ]
    act = plan_boo_fixed_run(INST, tree, hist, state=st, dry_run=False, package=PKG)
    assert act is not None
    assert act["action"] != "open_app"
    # handle_interrupt may close a leftover sheet first; that is also in-app
    # recovery (not open_app). Otherwise first ladder rung is Match tab.
    step = (act.get("fastpath_step") or "").lower()
    reason = act.get("reason") or ""
    assert act["action"] in ("tap", "wait", "press_button")
    assert (
        "match" in step
        or "recover" in step
        or "close" in step
        or "int_close" in step
        or "Match" in reason
        or "Close" in reason
        or "recover" in reason.lower()
    )


def test_recovery_ladder_avoids_same_decision_key():
    """Varied recover rungs must not share one planner decision key forever."""
    # No Close node → skips handle_interrupt close; settle already exhausted.
    tree = """
    <hierarchy windows="1" nodes="3" empty="false" mode="compact"
     packages="enterprises.dating.boo">
      <w id="active" t="active" p="enterprises.dating.boo" f="1">
        <n d="Boo" xy="540,200" b="400,100,680,300"/>
        <n t="Hang tight" xy="540,900" b="100,850,980,950"/>
      </w>
    </hierarchy>
    """
    st = {
        "boo_run": {"likes": 0, "phase": "likes", "recover": 0, "settle_n": 5},
        "fg_package": PKG,
    }
    hist = [
        f"Opened Boo[{PKG}]",
        "tap(1,1) — like",
        "Went back — Paid popup",
    ]
    keys = []
    ignore_flags = []
    for _ in range(4):
        act = plan_boo_fixed_run(INST, tree, hist, state=st, dry_run=False, package=PKG)
        assert act is not None and act["action"] != "open_app"
        keys.append(_planner_decision_key(act))
        ignore_flags.append(bool(act.get("_ignore_same_decision")))
        hist.append(f"{act['action']} — {act.get('reason')}")
        st["boo_run"]["settle_n"] = 5
    distinct = {k for k in keys if k}
    # Varied ladder keys and/or per-step ignore flag prevent same-decision×3
    assert len(distinct) >= 2 or any(ignore_flags)


def test_plan_next_action_forwards_package_no_open_app_loop():
    """cloud_agent plan_next_action must forward FG package into boo planner."""
    tree = _post_back_boo_no_packages()
    st = {
        "boo_run": {
            "likes": 0,
            "phase": "likes",
            "awaiting": False,
            "sig": "Amy",
            "unverified": 1,
            "recover": 0,
        }
    }
    hist = [
        "job-start back-to-root",
        f"Opened Boo[{PKG}] — Open Boo (boo_fixed_run)",
        "tap(749,2030) — Boo free like 1/10 (boo_fixed_run)",
        "Went back (GLOBAL_ACTION_BACK) — Paid popup — Back "
        "(never Continue/Buy/Upgrade) (paid_popup_guard)",
    ]
    acts = []
    for _ in range(3):
        act = plan_next_action(
            INST,
            tree,
            hist,
            package=PKG,
            agent_state=st,
            dry_run=False,
        )
        acts.append(act)
        assert act["action"] != "open_app"
        assert act["action"] != "fail"
        hist.append(f"{act['action']} — {act.get('reason')}")
    assert _fg_matches_open_target("Boo", PKG)


def test_fg_hint_alone_blocks_open_app_even_without_tree_pkg():
    """Tree with no Boo markers at all, but FG hint says Boo → in-app recover."""
    tree = (
        '<hierarchy windows="1" nodes="1" empty="false">'
        '<w id="active"><n t="Loading" xy="540,1200"/></w></hierarchy>'
    )
    assert PKG not in tree
    st = {"boo_run": {"likes": 0, "phase": "likes", "recover": 0}}
    act = plan_boo_fixed_run(
        INST,
        tree,
        [f"Opened Boo[{PKG}]", "Went back — Paid popup"],
        state=st,
        dry_run=False,
        package=PKG,
    )
    assert act is not None
    assert act["action"] != "open_app"
    assert act["action"] in ("tap", "wait", "press_button")


def test_without_fg_hint_still_opens_when_not_boo():
    """Launcher / wrong FG may still open_app — only FG=Boo is blocked."""
    tree = (
        '<hierarchy windows="1" nodes="2" empty="false" '
        'packages="com.sec.android.app.launcher">'
        '<w id="active" p="com.sec.android.app.launcher" f="1">'
        '<n t="Boo" c="1" xy="200,400"/></w></hierarchy>'
    )
    st = {"boo_run": {"likes": 0, "phase": "likes", "recover": 0}}
    act = plan_boo_fixed_run(
        INST,
        tree,
        ["Went home"],
        state=st,
        dry_run=False,
        package="com.sec.android.app.launcher",
    )
    assert act is not None
    assert act["action"] == "open_app"


def test_after_send_wait_opens_boo_when_hily_foreground():
    """task_9395603d26f9b443: paid_popup Back left Hily FG during send wait.

    Old path kept emitting 'awaiting send animation / next card' ×3 →
    Fixed swipe stuck. Must open_app Boo when not FG; never while Boo IS FG.
    """
    hily_tree = (
        '<hierarchy windows="1" nodes="3" empty="false" mode="compact" '
        'packages="com.hily.app">'
        '<w id="active" t="active" p="com.hily.app" f="1">'
        '<n t="Evie, 22" i="userNameAgeField" xy="300,1700"/>'
        '<n i="ActionButton_LIKE" d="Like" c="1" xy="750,1959"/>'
        '<n i="bottomNavTab_1" d="Finder" c="1" xy="142,2190"/>'
        "</w></hierarchy>"
    )
    assert not boo_in_foreground(hily_tree, package="com.hily.app")
    inst = "fixed boo message_likes messages 2 likes 10"
    msg = "hey how are you"
    st = {
        "boo_run": {
            "likes": 0,
            "phase": "message",
            "match_msgs": 0,
            "after_send": {"to": "Amy", "taps": 1, "waits": 0},
            "opener": {"text": msg},
            "recover": 0,
        },
        "fg_package": "com.hily.app",
    }
    hist = [
        f"Opened Boo[{PKG}]",
        "tap — Boo: send 'hey' to Amy (paper plane arrow)",
        "Went back (GLOBAL_ACTION_BACK) — Paid popup — Back "
        "(never Continue/Buy/Upgrade) (paid_popup_guard)",
    ]
    act = plan_boo_fixed_run(
        inst,
        hily_tree,
        hist,
        state=st,
        dry_run=False,
        package="com.hily.app",
        message=msg,
    )
    assert act is not None
    assert act["action"] == "open_app"
    assert act.get("fastpath_step") == "boo_open"
    assert "waiting for the send animation" not in (act.get("reason") or "").lower()

    # Same pending state but Boo still FG → wait, never open_app (PR #165).
    boo_tree = (
        '<hierarchy windows="1" nodes="2" empty="false" mode="compact" '
        f'packages="{PKG}">'
        f'<w id="active" t="active" p="{PKG}" f="1">'
        '<n d="Boo" xy="540,200"/>'
        '<n t="Sending…" xy="540,900"/>'
        "</w></hierarchy>"
    )
    st_fg = {
        "boo_run": {
            "likes": 0,
            "phase": "message",
            "match_msgs": 0,
            "after_send": {"to": "Amy", "taps": 1, "waits": 0},
            "opener": {"text": msg},
            "recover": 0,
        },
        "fg_package": PKG,
    }
    wait = plan_boo_fixed_run(
        inst,
        boo_tree,
        hist,
        state=st_fg,
        dry_run=False,
        package=PKG,
        message=msg,
    )
    assert wait is not None
    assert wait["action"] == "wait"
    assert "send animation" in (wait.get("reason") or "").lower()
