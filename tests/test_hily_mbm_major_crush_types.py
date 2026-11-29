"""Hily MBM with free Major Crush copy must TYPE, not Back as paywall.

#127 added bare 'major crush' to paywall detection. Live MBM sheets say
'Send Major Crush as a special like…' so the planner Back'd in a loop and
never typed an opener.
"""

from __future__ import annotations

from pathlib import Path

from backend.hily_fixed_first_contact import (
    _is_message_limit_paywall,
    _is_paywall,
    plan_hily_fixed_first_contact,
)
from backend.hily_fixed_run import plan_hily_fixed_run

FIX = Path(__file__).resolve().parent / "fixtures" / "dm"


def _shann() -> str:
    return (FIX / "hily_mbm_shann.xml").read_text(encoding="utf-8")


def _typed() -> str:
    return (FIX / "hily_mbm_typed.xml").read_text(encoding="utf-8")


def _unlock() -> str:
    return (FIX / "hily_unlock_features_paywall.xml").read_text(encoding="utf-8")


def test_mbm_major_crush_copy_is_not_paywall():
    tree = _shann()
    assert not _is_paywall(tree)
    assert not _is_message_limit_paywall(tree)
    assert _is_message_limit_paywall(_unlock())
    assert _is_paywall(_unlock())


def test_mbm_with_major_crush_types_opener_not_back():
    st: dict = {}
    act = plan_hily_fixed_first_contact(
        "send 5 first contact messages on hily",
        _shann(),
        ["Opened Hily", "Open chat_request"],
        state=st,
        dry_run=False,
        message="hey how are you",
        target=5,
    )
    assert act is not None
    assert act["action"] == "type"
    assert act["fastpath_step"] == "hily_fixed_fc_type"
    assert (act.get("text") or "").strip()
    assert act.get("button") != "back"
    assert "paywall" not in (act.get("reason") or "").lower()


def test_major_crush_mbm_back_loop_does_not_happen():
    """Reproduce #127 bug: open MBM → Back → open → Back, never type."""
    st: dict = {}
    hist = ["Opened Hily"]
    acts = []
    for _ in range(4):
        act = plan_hily_fixed_first_contact(
            "send 5 first contact messages on hily",
            _shann(),
            hist,
            state=st,
            dry_run=False,
            message="good evening, how was your day?",
            target=5,
        )
        assert act is not None
        acts.append(act)
        hist.append(f"{act['action']} — {act.get('reason')}")
        # Once we type, stop (typed flag set)
        if act["action"] == "type":
            break
    assert any(a["action"] == "type" for a in acts)
    assert all(a.get("button") != "back" for a in acts)
    assert all(a.get("fastpath_step") != "hily_fixed_fc_paywall_back" for a in acts)


def test_hily_run_types_on_shann_mbm():
    st: dict = {"hily_run": {"likes": 0, "sent": 0, "phase": "message"}}
    act = plan_hily_fixed_run(
        "fixed hily message 5 likes 30",
        _shann(),
        ["Opened Hily"],
        state=st,
        dry_run=False,
        message="hi miss you look beautiful",
    )
    assert act is not None
    assert act["action"] == "type"
    assert (act.get("text") or "").strip()
    assert act.get("button") != "back"


def test_unlock_features_still_closes_then_likes():
    """Real pack sheet must still end messaging (not type through it)."""
    st = {
        "bulk_message_new": {
            "done": 2,
            "typed": True,
            "awaiting_sent": "hey how are you",
            "send_retry": 1,
        }
    }
    act = plan_hily_fixed_first_contact(
        "send 5 first contact messages on hily",
        _unlock(),
        ["Opened Hily", "Hily Send again"],
        state=st,
        dry_run=False,
        message="hey how are you",
        target=5,
    )
    assert act["action"] == "tap"
    assert act["fastpath_step"] == "hily_fixed_fc_limit_close"
    act2 = plan_hily_fixed_first_contact(
        "send 5 first contact messages on hily",
        _unlock(),
        ["Opened Hily", "tap X"],
        state=st,
        dry_run=False,
        message="hey how are you",
        target=5,
    )
    assert act2["action"] == "done"
    assert act2.get("stopped_reason") == "message_limit"
