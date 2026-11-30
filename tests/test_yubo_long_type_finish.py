"""Long-opener partial type: finish with humanize suffix, clear sticky on skip.

Evidence:
  task_5b248fbf5f72ac06 — 41-char "how was your day?" sent; 61-char treating
  sticky typed×2 then skip forever (sticky not cleared).
  task_dc03465154a25acf — apostrophe-free 66-char e12 text_landed but never
  sent; later home-screen Dunelm mistaken for a deck card.
"""

from __future__ import annotations

from pathlib import Path

from backend import cloud_agent as ca
from backend.yubo_card_first_contact import (
    _tree_has_yubo_package,
    plan_yubo_card_first_contact,
)

FIX = Path(__file__).parent / "fixtures" / "dm"
DIRECT = (FIX / "yubo_card_direct_r46.xml").read_text(encoding="utf-8")
DECK = (FIX / "yubo_card_deck_chloe_r46.xml").read_text(encoding="utf-8")
INSTR = "send 2 first contact messages on yubo"
LONG = "Good evening beautiful, hope you are ending the day on a good note"


def _seed(st: dict, text: str = LONG) -> None:
    st.setdefault(
        "opener_library",
        {
            "templates": [
                {"id": "e12", "text": text, "bucket": "evening", "enabled": True},
                {
                    "id": "n02",
                    "text": "Simple hello, how are you?",
                    "bucket": "any",
                    "enabled": True,
                },
            ]
        },
    )
    yc = st.setdefault("yubo_card", {})
    yc["text"] = text


def _editable_tree(text: str) -> str:
    """Minimal Direct-sheet tree with an EditText holding ``text``."""
    return (
        '<hierarchy windows="1" nodes="4" partial="false" empty="false" '
        'mode="compact" packages="co.yellw.yellowapp">\n'
        '<node cls="android.widget.FrameLayout" clickable="false" '
        'bounds="[0,0][1080,2400]" x="540" y="1200"/>\n'
        f'<node cls="android.widget.EditText" editable="true" clickable="true" '
        f'text="{text}" hint="Send a message" '
        'bounds="[80,2100][900,2240]" x="490" y="2170"/>\n'
        '<node cls="android.widget.ImageButton" clickable="true" text="" '
        'bounds="[920,2100][1040,2240]" x="980" y="2170"/>\n'
        '<node cls="android.widget.TextView" clickable="true" text="Direct" '
        'bounds="[700,500][900,580]" x="800" y="540"/>\n'
        "</hierarchy>\n"
    )


def test_tree_has_yubo_package_gate():
    assert _tree_has_yubo_package(DECK) is True
    launcher = (
        '<hierarchy windows="1" nodes="2" packages="com.sec.android.app.launcher">'
        '<node text="Dunelm" bounds="[42,400][200,500]" x="42" y="450"/>'
        "</hierarchy>"
    )
    assert _tree_has_yubo_package(launcher) is False


def test_launcher_dunelm_not_treated_as_deck_card():
    """task_dc034: home Dunelm must not open_send — reopen Yubo instead."""
    st: dict = {}
    _seed(st)
    launcher = (
        '<hierarchy windows="1" nodes="6" partial="false" empty="false" '
        'mode="compact" packages="com.sec.android.app.launcher">\n'
        '<node cls="android.widget.TextView" text="Dunelm" '
        'bounds="[42,380][220,520]" x="42" y="450" x1="42"/>\n'
        '<node cls="android.widget.TextView" text="Personal" '
        'bounds="[40,100][200,160]" x="120" y="130"/>\n'
        "</hierarchy>\n"
    )
    a = plan_yubo_card_first_contact(
        INSTR, launcher, [], state=st, message=LONG, target=2
    )
    assert a["fastpath_step"] == "yubo_card_open_app"
    assert a.get("app") == "Yubo"


def test_skip_clears_sticky_long_opener():
    """After rotate+retries fail, skip clears sticky so next card is fresh."""
    st: dict = {}
    _seed(st, LONG)
    assert st["yubo_card"]["text"] == LONG
    plan_yubo_card_first_contact(INSTR, DECK, [], state=st, message=LONG, target=2)
    a = plan_yubo_card_first_contact(
        INSTR, DIRECT, [], state=st, message=LONG, target=2
    )
    if a["fastpath_step"] == "yubo_card_select_direct":
        a = plan_yubo_card_first_contact(
            INSTR, DIRECT, [], state=st, message=LONG, target=2
        )
    assert a["fastpath_step"] == "yubo_card_type"
    # Burn typed_n to 2 → rotate to shorter saved template
    plan_yubo_card_first_contact(INSTR, DIRECT, [], state=st, message=LONG, target=2)
    a = plan_yubo_card_first_contact(
        INSTR, DIRECT, [], state=st, message=LONG, target=2
    )
    assert a["fastpath_step"] == "yubo_card_type_rotate"
    assert a["text"] == "Simple hello, how are you?"
    # Burn 2 more attempts on the alternate → skip + clear sticky
    plan_yubo_card_first_contact(INSTR, DIRECT, [], state=st, message=LONG, target=2)
    a = plan_yubo_card_first_contact(
        INSTR, DIRECT, [], state=st, message=LONG, target=2
    )
    assert a["fastpath_step"] == "yubo_card_skip_current"
    assert not st["yubo_card"].get("text"), st["yubo_card"]


def test_yubo_finish_partial_type_suffix_then_complete():
    """Prefix in box → humanize suffix (clear=False), never paste-primary."""
    want = LONG
    prefix = want[:28]
    trees = [_editable_tree(prefix), _editable_tree(want)]
    calls: list = []

    def call_device(device_id, command, params=None, timeout_s=5, **kw):
        calls.append((command, dict(params or {})))
        if command == "get_ui_tree":
            return {"tree": trees.pop(0) if trees else _editable_tree(want)}
        if command == "input_text":
            return {"ok": True, "via": "ime", "humanize": params.get("humanize")}
        return {"ok": True}

    action: dict = {"planner": "yubo_card_fixed_first_contact_no_llm_handoff"}
    ca._yubo_finish_partial_type("dev1", call_device, action, want)
    assert action.get("_yubo_type_complete") is True
    assert action.get("_yubo_composer") == want
    input_calls = [p for c, p in calls if c == "input_text"]
    assert input_calls, calls
    assert input_calls[0]["clear"] is False
    assert input_calls[0]["humanize"] is True
    assert input_calls[0]["text"] == want[len(prefix) :]
    assert all(p.get("humanize") is True for p in input_calls)


def test_yubo_finish_partial_type_empty_retries_full_humanize():
    """Empty/garbled → clear + humanize once (never humanize=False paste)."""
    want = "Simple hello, how are you?"
    trees = [_editable_tree(""), _editable_tree(want)]
    calls: list = []

    def call_device(device_id, command, params=None, timeout_s=5, **kw):
        calls.append((command, dict(params or {})))
        if command == "get_ui_tree":
            return {"tree": trees.pop(0) if trees else _editable_tree(want)}
        if command == "input_text":
            return {"ok": True, "via": "ime"}
        return {"ok": True}

    action: dict = {}
    ca._yubo_finish_partial_type("dev1", call_device, action, want)
    input_calls = [p for c, p in calls if c == "input_text"]
    assert input_calls
    assert input_calls[0]["clear"] is True
    assert input_calls[0]["humanize"] is True
    assert input_calls[0]["text"] == want
    assert action.get("_yubo_type_complete") is True
    assert not any(p.get("humanize") is False for p in input_calls)
