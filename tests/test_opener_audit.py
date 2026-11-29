"""Unit tests for scripts/opener_audit.py classifier (no AWS)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "opener_audit.py"


def _load():
    spec = importlib.util.spec_from_file_location("opener_audit", SCRIPT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_classify_saved_vs_defaults_and_banks():
    m = _load()
    saved = {m.norm_text("hey, how's your week going?"), m.norm_text("coffee later?")}
    defaults = m.load_default_texts()
    assert m.norm_text("hi miss") in defaults

    in_saved, cause = m.classify_send(
        "hey, how's your week going?",
        saved=saved,
        defaults=defaults,
        app="com.hily.app",
        has_opener_library=False,
    )
    assert in_saved is True
    assert cause == m.CAUSE_SAVED

    in_saved, cause = m.classify_send(
        "hi miss",
        saved=saved,
        defaults=defaults,
        app="com.hily.app",
        has_opener_library=False,
    )
    assert in_saved is False
    assert cause == m.CAUSE_NO_LIB_DEFAULTS

    in_saved, cause = m.classify_send(
        "hi miss",
        saved=saved,
        defaults=defaults,
        app="com.hily.app",
        has_opener_library=True,
        source="llm",
        planner="bulk_message_heuristic",
    )
    assert in_saved is False
    assert cause == m.CAUSE_GUARD_DEFAULT

    # Bank-only line not in defaults (synthetic)
    in_saved, cause = m.classify_send(
        "unique bank only line xyz",
        saved=saved,
        defaults=defaults,
        app="com.hily.app",
        has_opener_library=False,
    )
    assert in_saved is False
    # Not in bank either → other
    assert cause == m.CAUSE_OTHER


def test_classify_message_bank_when_not_default():
    m = _load()
    # Temporarily treat bank line as non-default
    saved: set = set()
    defaults = {m.norm_text("something else")}
    # "good morning" is in Hily MESSAGE_BANK
    in_saved, cause = m.classify_send(
        "good morning",
        saved=saved,
        defaults=defaults,
        app="com.hily.app",
        has_opener_library=True,
    )
    assert in_saved is False
    assert cause == m.CAUSE_MESSAGE_BANK


def test_extract_sends_from_job_sticky_and_history():
    m = _load()
    job = {
        "job_id": "task_x",
        "dating_app": "com.hily.app",
        "workflow_name": "Best Apps",
        "created_at": 1700000000,
        "state": {
            "last_composed_text": "hi miss",
            "last_composed_source": "template",
            "history": [
                "Opened Hily",
                "type 'hello miss' into composer",
            ],
            "hily_run": {
                "fc": {
                    "bulk_message_new": {
                        "done": 1,
                        "typed": True,
                        "text": "hey how are you",
                        "template_id": "n01",
                    }
                }
            },
        },
    }
    sends = m.extract_sends_from_job(job)
    texts = {m.norm_text(s["text"]) for s in sends}
    assert "hi miss" in texts
    assert "hello miss" in texts
    assert "hey how are you" in texts
    assert all(s["app"] == "com.hily.app" for s in sends)


def test_summarize_markdown_table():
    m = _load()
    rows = [
        {
            "app": "com.hily.app",
            "in_saved": False,
            "cause": m.CAUSE_NO_LIB_DEFAULTS,
        },
        {
            "app": "com.hily.app",
            "in_saved": True,
            "cause": m.CAUSE_SAVED,
        },
        {
            "app": "co.yellw.yellowapp",
            "in_saved": False,
            "cause": m.CAUSE_MESSAGE_BANK,
        },
    ]
    by_app, lines = m.summarize(rows)
    assert by_app["com.hily.app"]["total"] == 2
    assert by_app["com.hily.app"]["saved"] == 1
    assert by_app["com.hily.app"]["fallback"] == 1
    assert any("Hily" in ln and "2" in ln for ln in lines)
    assert lines[0].startswith("| App |")


def test_job_has_opener_library():
    m = _load()
    assert m.job_has_opener_library({}) is False
    assert m.job_has_opener_library({"opener_library": {"templates": []}}) is False
    assert (
        m.job_has_opener_library(
            {"state": {"opener_library": {"templates": [{"text": "x"}]}}}
        )
        is True
    )
