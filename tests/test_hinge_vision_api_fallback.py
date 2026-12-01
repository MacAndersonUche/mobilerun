"""Hinge vision gate: OpenAI→Gemini fallback + no clear-rewrite on API errors.

Regression for 2026-12-01 task_a0881dfee164be6d (live SHA 633bf341):
OpenAI 429 on ``hinge_comment_typed`` was treated as a visual NO, so PR #160
wiped a valid comment with ``clear_keys: 24`` and never tapped Send Like.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from backend.cloud_agent import _call_vision_yes_no
from backend.hinge_fixed_first_contact import (
    MAX_BC_TYPE_TRIES,
    SKIP_XY,
    plan_hinge_fixed_first_contact,
)

FIX = Path(__file__).resolve().parent / "fixtures" / "dm"
R53 = Path(__file__).resolve().parent / "fixtures" / "r53"

INSTR = (
    'send 5 first contact messages on hinge "Hey beautiful, warm smile, how are you?"'
)
TEXT = "Hey beautiful, warm smile, how are you?"


def _kb_tree() -> str:
    return (R53 / "hinge_inline_panel_keyboard_blind.xml").read_text(encoding="utf-8")


def _empty() -> str:
    return (FIX / "hinge_empty_tree.xml").read_text(encoding="utf-8")


def _st(**extra):
    bulk = {
        "done": 0,
        "typed": True,
        "_opened_discover": True,
        "_deck_seen": True,
        "_discover_waited": True,
        "awaiting_sheet": True,
        "heart_tries": 1,
        "_heart_y": 1356,
        "text": TEXT,
        "card_fail_streak": 0,
        "_bc": "send_tapped",
        "_bc_type_tries": 1,
    }
    bulk.update(extra)
    return {"bulk_message_new": bulk}


def _plan(tree: str, st: dict, hist: list, **kw):
    return plan_hinge_fixed_first_contact(
        INSTR,
        tree,
        hist,
        state=st,
        package="co.hinge.app",
        dry_run=False,
        message=TEXT,
        target=5,
        **kw,
    )


def test_vision_openai_429_falls_back_to_gemini_yes(monkeypatch):
    """OpenAI HTTP 429 → Gemini YES; provider logged as gemini."""
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("GEMINI_API_KEY", "gem-test")

    def boom(*_a, **_k):
        raise RuntimeError("HTTP Error 429: Too Many Requests")

    def gemini_yes(prompt, image_b64=None):
        assert image_b64, "Gemini vision must receive the screenshot"
        assert "comment text box" in prompt.lower() or "YES or NO" in prompt
        return "YES"

    with (
        patch("backend.cloud_agent._call_openai", side_effect=boom),
        patch("backend.cloud_agent._call_gemini", side_effect=gemini_yes),
    ):
        res = _call_vision_yes_no(
            'Does the comment box contain "hello"? Reply YES or NO only.',
            image_b64="fakejpeg",
        )
    assert res["ok"] is True
    assert res["raw"].upper().startswith("YES")
    assert res["provider"] == "gemini"
    assert res["error"] is None


def test_vision_gemini_yes_lets_send_like_proceed():
    """After a successful Gemini vision YES, send_tapped does not retype."""
    tree = _kb_tree()
    st = _st(
        _vision_last={
            "tag": "hinge_comment_typed",
            "ok": True,
            "raw": "YES",
            "provider": "gemini",
            "error": None,
            "api_error": False,
        }
    )
    hist = [
        f'Typed "{TEXT}"',
        "vision_check[hinge_comment_typed]=YES (YES) via gemini",
    ]
    act = _plan(tree, st, hist)
    # Must not wipe/retype — proceed toward probe / wait for panel close.
    assert act.get("action") != "type_keys"
    assert act.get("clear_keys") in (None, 0)
    assert "vision_api" not in (act.get("reason") or "").lower()
    assert act["action"] in ("wait", "tap")
    assert st["bulk_message_new"]["done"] == 0


def test_both_providers_fail_no_clear_retype_fails_clean(monkeypatch):
    """OpenAI + Gemini both down → vision_api_unavailable, never clear_keys."""
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("GEMINI_API_KEY", "gem-test")

    def boom(*_a, **_k):
        raise RuntimeError("HTTP Error 429: Too Many Requests")

    with (
        patch("backend.cloud_agent._call_openai", side_effect=boom),
        patch("backend.cloud_agent._call_gemini", side_effect=boom),
    ):
        res = _call_vision_yes_no(
            "Reply YES or NO only.",
            image_b64="fakejpeg",
        )
    assert res["ok"] is False
    assert res["raw"] == ""
    assert res["provider"] is None
    assert res["error"]
    assert "vision_api_unavailable" in res["error"]
    assert "429" in res["error"]

    tree = _kb_tree()
    st = _st(
        _bc_type_tries=1,
        _vision_last={
            "tag": "hinge_comment_typed",
            "ok": False,
            "raw": "",
            "provider": None,
            "error": res["error"],
            "api_error": True,
        },
    )
    hist = [
        f'Typed "{TEXT}"',
        f"vision_check[hinge_comment_typed]=ERROR ({res['error'][:60]})",
    ]
    act = _plan(tree, st, hist)
    assert act["action"] == "fail"
    assert act["fastpath_step"] == "hinge_fixed_fc_bc_vision_api"
    assert "vision_api_unavailable" in (act.get("reason") or "")
    # Must not clear + rewrite the already-typed comment.
    assert act.get("action") != "type_keys"
    assert st["bulk_message_new"].get("_bc") == "failed"
    assert st["bulk_message_new"]["done"] == 0


def test_empty_raw_api_error_does_not_retype_even_without_flag():
    """Empty raw (legacy exception path) is treated as API error, not visual NO."""
    tree = _kb_tree()
    st = _st(
        _bc_type_tries=1,
        _vision_last={
            "tag": "hinge_comment_typed",
            "ok": False,
            "raw": "",
        },
    )
    hist = [f'Typed "{TEXT}"', "vision_check[hinge_comment_typed]=NO ()"]
    act = _plan(tree, st, hist)
    assert act["action"] == "fail"
    assert act["fastpath_step"] == "hinge_fixed_fc_bc_vision_api"
    assert act.get("clear_keys") in (None, 0)


def test_genuine_visual_no_still_retries_then_skips():
    """A real vision NO (non-empty raw) still clear+retry, then Back-skip."""
    tree = _kb_tree()
    st = _st(
        _bc_type_tries=1,
        _vision_last={
            "tag": "hinge_comment_typed",
            "ok": False,
            "raw": "NO",
            "provider": "openai",
            "error": None,
            "api_error": False,
        },
    )
    hist = [f'Typed "{TEXT}"', "vision_check[hinge_comment_typed]=NO (NO) via openai"]
    act = _plan(tree, st, hist)
    assert act["action"] == "type_keys"
    assert act.get("clear_keys", 0) > 0
    assert act["fastpath_step"] == "hinge_fixed_fc_bc_type"
    assert st["bulk_message_new"]["_bc"] == "typed"

    st2 = _st(
        _bc_type_tries=MAX_BC_TYPE_TRIES,
        _vision_last={
            "tag": "hinge_comment_typed",
            "ok": False,
            "raw": "NO",
            "provider": "gemini",
            "api_error": False,
        },
    )
    act2 = _plan(tree, st2, hist)
    assert act2["action"] == "press_button"
    assert act2["button"] == "back"
    assert act2["fastpath_step"] == "hinge_fixed_fc_bc_verify_fail"
    assert st2["bulk_message_new"].get("_pending_skip") is True
    assert st2["bulk_message_new"]["done"] == 0


def test_pending_skip_dismisses_keyboard_before_discover_x():
    """After verify-fail Back, keyboard still up → Back again, then Discover X."""
    st = _st(
        awaiting_sheet=False,
        typed=False,
        _bc="",
        _pending_skip=True,
        last_skip_reason="screenshot did not show comment",
        card_fail_streak=1,
    )
    # Keyboard still covering Discover after the like-sheet Back.
    act = _plan(_kb_tree(), st, ["Back out of like sheet"])
    assert act["action"] == "press_button"
    assert act["button"] == "back"
    assert act["fastpath_step"] == "hinge_fixed_fc_skip_dismiss_kb"
    assert st["bulk_message_new"].get("_pending_skip") is True
    assert st["bulk_message_new"].get("_pending_skip_kb_done") is True

    # Keyboard gone → Discover X (never Rewind).
    act2 = _plan(_empty(), st, ["Back out of like sheet", "Dismiss keyboard"])
    assert act2["action"] == "tap"
    assert (act2["x"], act2["y"]) == SKIP_XY
    assert act2["y"] != 1830
    assert act2["fastpath_step"] == "hinge_fixed_fc_skip_after_back"
    assert st["bulk_message_new"].get("_pending_skip") is None


def test_pending_skip_kb_dismiss_is_one_shot():
    """If keyboard stays up after the dismiss Back, still tap Discover X."""
    st = _st(
        awaiting_sheet=False,
        typed=False,
        _bc="",
        _pending_skip=True,
        _pending_skip_kb_done=True,
        last_skip_reason="comment did not land",
        card_fail_streak=1,
    )
    act = _plan(_kb_tree(), st, ["Dismiss keyboard before Discover X"])
    assert act["action"] == "tap"
    assert (act["x"], act["y"]) == SKIP_XY
    assert act["fastpath_step"] == "hinge_fixed_fc_skip_after_back"


def test_call_gemini_receives_inline_image(monkeypatch):
    """_call_gemini posts inlineData when image_b64 is provided."""
    monkeypatch.setenv("GEMINI_API_KEY", "gem-test")
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)

    captured: dict = {}

    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b'{"candidates":[{"content":{"parts":[{"text":"YES"}]}}]}'

    def fake_urlopen(req, timeout=40):
        import json as _json

        captured["url"] = req.full_url
        captured["body"] = _json.loads(req.data.decode())
        return _Resp()

    with patch("backend.cloud_agent.urllib.request.urlopen", side_effect=fake_urlopen):
        from backend.cloud_agent import _call_gemini

        out = _call_gemini("Reply YES or NO only.", image_b64="abc123jpeg")
    assert out == "YES"
    parts = captured["body"]["contents"][0]["parts"]
    assert parts[0]["text"].startswith("Reply YES")
    assert parts[1]["inlineData"]["mimeType"] == "image/jpeg"
    assert parts[1]["inlineData"]["data"] == "abc123jpeg"


def test_no_keys_returns_vision_api_unavailable(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    res = _call_vision_yes_no("YES or NO?", image_b64="x")
    assert res["ok"] is False
    assert "vision_api_unavailable" in (res["error"] or "")
