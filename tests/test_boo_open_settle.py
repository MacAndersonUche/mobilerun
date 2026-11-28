"""Boo open must settle on discovery — never Back the splash closed."""

from __future__ import annotations

from pathlib import Path

from backend.boo_fixed_run import boo_on_deck, plan_boo_fixed_run

FIX = Path(__file__).resolve().parent / "fixtures" / "dm"
LIVE = (FIX / "boo_live_deck_dm_icon.xml").read_text(encoding="utf-8")


def _splash() -> str:
    """Sparse Boo tree right after open (not yet a readable deck)."""
    return """
    <hierarchy windows="1" nodes="3" empty="false" mode="compact"
     packages="enterprises.dating.boo">
      <w id="active" t="active" p="enterprises.dating.boo" f="1">
        <n d="Boo" xy="540,1200" b="400,1100,680,1300"/>
      </w>
    </hierarchy>
    """


def test_live_deck_fixture_is_on_deck():
    assert boo_on_deck(LIVE)


def test_splash_is_not_deck():
    assert not boo_on_deck(_splash())


def test_after_open_waits_instead_of_back():
    st: dict = {}
    act = plan_boo_fixed_run(
        "fixed boo likes messages 0 likes 10",
        _splash(),
        ["Opened Boo[enterprises.dating.boo]"],
        state=st,
        dry_run=False,
    )
    assert act is not None
    assert act["action"] == "wait"
    assert act["fastpath_step"] == "boo_settle"
    assert "never Back" in (act.get("reason") or "")
    assert act.get("button") != "back"


def test_open_back_loop_does_not_fail_immediately():
    """Previously: Open → Back → Open → Back ×N → Could not open Boo."""
    st: dict = {}
    hist = ["Opened Boo[enterprises.dating.boo]"]
    acts = []
    for _ in range(4):
        act = plan_boo_fixed_run(
            "fixed boo message_likes messages 4 likes 30",
            _splash(),
            hist,
            state=st,
            dry_run=False,
        )
        assert act is not None
        acts.append(act)
        hist.append(f"{act['action']} — {act.get('reason')}")
    assert all(a["action"] != "fail" for a in acts)
    assert all(a.get("button") != "back" for a in acts)
    assert any(a["fastpath_step"] == "boo_settle" for a in acts)


def test_deck_after_settle_likes():
    st = {"boo_run": {"likes": 0, "phase": "likes", "settle_n": 2}}
    act = plan_boo_fixed_run(
        "fixed boo likes messages 0 likes 2",
        LIVE,
        ["Opened Boo", "wait — settle"],
        state=st,
        dry_run=False,
    )
    assert act is not None
    assert act["action"] == "tap"
    assert "like" in (act.get("reason") or "").lower()
