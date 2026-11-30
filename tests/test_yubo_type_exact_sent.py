"""Yubo: exact EditText match after humanize; count only on sent confirmation.

No humanize=False / one-shot paste (#146 empty-box). Prefix → suffix×3;
garbled → clear+humanize once; still short → planner skip + clear sticky.
"""

from __future__ import annotations

from pathlib import Path

from backend import cloud_agent as ca
from backend.yubo_card_first_contact import (
    plan_yubo_card_first_contact,
    sent_seen,
)

FIX = Path(__file__).parent / "fixtures" / "dm"
DECK = (FIX / "yubo_card_deck_chloe_r46.xml").read_text(encoding="utf-8")
DIRECT = (FIX / "yubo_card_direct_r46.xml").read_text(encoding="utf-8")
TYPED = (FIX / "yubo_card_typed_r46.xml").read_text(encoding="utf-8")
SENT = (FIX / "yubo_card_sent_r46.xml").read_text(encoding="utf-8")
INSTR = "send 2 first contact messages on yubo"
LONG = "Good evening beautiful, what was the best part of your day?"


def _editable_tree(text: str) -> str:
    return (
        '<hierarchy windows="1" nodes="4" partial="false" empty="false" '
        'mode="compact" packages="co.yellw.yellowapp">\n'
        '<node cls="android.widget.FrameLayout" clickable="false" '
        'bounds="[0,0][1080,2400]" x="540" y="1200"/>\n'
        f'<node cls="android.widget.EditText" editable="true" clickable="true" '
        f'text="{text}" hint="Send a message" '
        'bounds="[80,2100][900,2240]" x="490" y="2170"/>\n'
        '<node cls="android.widget.TextView" clickable="true" text="Direct" '
        'bounds="[700,500][900,580]" x="800" y="540"/>\n'
        '<node cls="android.widget.TextView" clickable="false" text="Blast" '
        'bounds="[100,500][200,580]" x="150" y="540"/>\n'
        "</hierarchy>\n"
    )


def _seed(st: dict, text: str = LONG) -> None:
    st.setdefault(
        "opener_library",
        {
            "templates": [
                {"id": "t1", "text": text, "bucket": "evening", "enabled": True},
                {
                    "id": "n02",
                    "text": "Simple hello, how are you?",
                    "bucket": "any",
                    "enabled": True,
                },
            ]
        },
    )
    yc = st.setdefault("yubo_card", {"sent": 0, "cards": 0, "phase": "open"})
    yc["text"] = text
    yc.setdefault("sent", 0)


def test_norm_opener_curly_quotes_and_whitespace():
    assert ca._yubo_norm_opener("  Hey\u2019s   day  ") == "hey's day"


def test_suffix_up_to_three_then_complete_no_paste():
    want = LONG
    # progressive prefixes then full
    trees = [
        _editable_tree(want[:20]),
        _editable_tree(want[:35]),
        _editable_tree(want[:50]),
        _editable_tree(want),
    ]
    calls: list = []

    def call_device(device_id, command, params=None, timeout_s=5, **kw):
        calls.append((command, dict(params or {})))
        if command == "get_ui_tree":
            return {"tree": trees.pop(0) if trees else _editable_tree(want)}
        if command == "input_text":
            return {"ok": True, "via": "ime"}
        return {"ok": True}

    action: dict = {}
    ca._yubo_finish_partial_type("dev1", call_device, action, want, max_suffix=3)
    assert action.get("_yubo_type_complete") is True
    inputs = [p for c, p in calls if c == "input_text"]
    assert len(inputs) == 3
    assert all(p.get("humanize") is True for p in inputs)
    assert all(p.get("clear") is False for p in inputs)
    assert all(p.get("humanize") is not False for p in inputs)


def test_garbled_box_clear_retype_humanize_never_paste():
    want = LONG
    trees = [
        _editable_tree("zzzz wrong garbage"),
        _editable_tree(want),
    ]
    calls: list = []

    def call_device(device_id, command, params=None, timeout_s=5, **kw):
        calls.append((command, dict(params or {})))
        if command == "get_ui_tree":
            return {"tree": trees.pop(0) if trees else _editable_tree(want)}
        if command == "input_text":
            return {"ok": True}
        return {"ok": True}

    action: dict = {}
    ca._yubo_finish_partial_type("dev1", call_device, action, want)
    inputs = [p for c, p in calls if c == "input_text"]
    assert inputs
    assert inputs[0]["clear"] is True
    assert inputs[0]["humanize"] is True
    assert inputs[0]["text"] == want
    assert action.get("_yubo_type_complete") is True
    assert not any(p.get("humanize") is False for _, p in calls if _ == "input_text")


def test_still_incomplete_marks_not_complete():
    want = LONG
    prefix = want[:25]

    def call_device(device_id, command, params=None, timeout_s=5, **kw):
        if command == "get_ui_tree":
            return {"tree": _editable_tree(prefix)}
        return {"ok": True}

    action: dict = {}
    ca._yubo_finish_partial_type("dev1", call_device, action, want, max_suffix=3)
    assert action.get("_yubo_type_complete") is False
    assert ca._yubo_norm_opener(
        action.get("_yubo_composer") or ""
    ) != ca._yubo_norm_opener(want)


def test_sent_seen_message_sent_toast():
    assert sent_seen(SENT, "hey how are you")
    assert not sent_seen(TYPED, "hey how are you")
    assert not sent_seen(DECK, "hey how are you")


def test_deck_after_send_waits_not_counts():
    st: dict = {}
    _seed(st, "hey how are you")
    for t in (DECK, DIRECT, TYPED):
        plan_yubo_card_first_contact(
            INSTR, t, [], state=st, message="hey how are you", target=1
        )
    a = plan_yubo_card_first_contact(
        INSTR, DECK, [], state=st, message="hey how are you", target=1
    )
    assert a["fastpath_step"] == "yubo_card_wait_sent"
    assert st["yubo_card"]["sent"] == 0


def test_message_sent_toast_counts():
    st: dict = {}
    _seed(st, "hey how are you")
    for t in (DECK, DIRECT, TYPED):
        plan_yubo_card_first_contact(
            INSTR, t, [], state=st, message="hey how are you", target=1
        )
    a = plan_yubo_card_first_contact(
        INSTR, SENT, [], state=st, message="hey how are you", target=1
    )
    assert st["yubo_card"]["sent"] == 1
    assert a["fastpath_step"] in (
        "yubo_card_close_sheet",
        "yubo_card_fixed_like_swipe",
    )


def test_steps_detail_keep_covers_ten_cards():
    assert ca.STEPS_DETAIL_KEEP >= 120


def test_after_two_fails_rotates_to_shortest_eligible_template(monkeypatch):
    """2 failed exact types → clear + shortest other saved template (no paste)."""
    from backend.yubo_card_first_contact import _shortest_alternate_opener

    monkeypatch.setattr(
        "mobilerun.dating.openers.bucket_for_local_time", lambda now=None: "evening"
    )

    long = "Good evening beautiful, what was the best part of your day?"
    short = "Hi"
    mid = "Hey there friend"
    lib = {
        "templates": [
            {"id": "long", "text": long, "bucket": "evening", "enabled": True},
            {"id": "mid", "text": mid, "bucket": "any", "enabled": True},
            {"id": "short", "text": short, "bucket": "any", "enabled": True},
            {
                "id": "morning_only",
                "text": "x",
                "bucket": "morning",
                "enabled": True,
            },
        ]
    }
    st: dict = {
        "opener_library": lib,
        "yubo_card": {
            "sent": 0,
            "cards": 1,
            "phase": "open",
            "text": long,
            "template_id": "long",
            "typed_n": 0,
        },
    }
    # Unit: shortest alternate prefers "Hi" over mid among evening/any
    alt = _shortest_alternate_opener(st["yubo_card"], st)
    assert alt == short
    assert st["yubo_card"]["template_id"] == "short"

    # Planner: after 2 type fails on long, rotate to shortest
    st2: dict = {
        "opener_library": lib,
        "yubo_card": {
            "sent": 0,
            "cards": 1,
            "phase": "open",
            "text": long,
            "template_id": "long",
            "typed_n": 0,
            "card": "Jade",
        },
    }
    a = plan_yubo_card_first_contact(
        INSTR, DIRECT, [], state=st2, message=long, target=2
    )
    if a["fastpath_step"] == "yubo_card_select_direct":
        a = plan_yubo_card_first_contact(
            INSTR, DIRECT, [], state=st2, message=long, target=2
        )
    assert a["fastpath_step"] == "yubo_card_type"
    assert a["text"] == long
    plan_yubo_card_first_contact(INSTR, DIRECT, [], state=st2, message=long, target=2)
    a = plan_yubo_card_first_contact(
        INSTR, DIRECT, [], state=st2, message=long, target=2
    )
    assert a["fastpath_step"] == "yubo_card_type_rotate"
    assert a.get("clear") is True
    assert a["text"] == short
    assert st2["yubo_card"].get("rotated_opener") is True
    assert "humanize" not in a  # cloud defaults humanize=True; never False
    # Alternate also fails twice → skip
    plan_yubo_card_first_contact(INSTR, DIRECT, [], state=st2, message=long, target=2)
    a = plan_yubo_card_first_contact(
        INSTR, DIRECT, [], state=st2, message=long, target=2
    )
    assert a["fastpath_step"] == "yubo_card_skip_current"
    assert st2["yubo_card"]["sent"] == 0
    assert not st2["yubo_card"].get("text")
