"""Hard rule: typed message bodies must be bank or user text — never AI rewrite."""

from backend.cloud_agent import plan_next_action
from backend.message_text_guard import (
    allowed_message_texts,
    enforce_message_text,
    extract_user_message_text,
    strip_em_en_dashes,
)
from mobilerun.dating.text_sanitize import contains_em_en_dash

INSTR = "go on whatsapp message precious achalugo and say hi baby"


def test_extract_user_message_from_task():
    assert extract_user_message_text(INSTR) == "hi baby"
    assert (
        extract_user_message_text('instagram message jane and say "hello there"')
        == "hello there"
    )
    # Must NOT capture "a message to …" from "send a message to X say Y"
    assert (
        extract_user_message_text(
            "whatsapp send a message to precious acahlugo say hi baby"
        )
        == "hi baby"
    )
    assert extract_user_message_text("open settings") is None


def test_enforce_accepts_exact_user_text():
    action = {
        "action": "type",
        "text": "hi baby",
        "reason": "Type message (whatsapp heuristic)",
    }
    out = enforce_message_text(action, INSTR)
    assert out["action"] == "type"
    assert out["text"] == "hi baby"
    assert out["_text_source"] in ("exact_allow", "casefold_allow")


def test_enforce_forces_user_text_when_llm_rewrites():
    action = {
        "action": "type",
        "text": "Hey Precious 😊 missing you!",  # LLM rewrite — forbidden
        "reason": "Type a friendly message",
        "planner": "llm",
    }
    out = enforce_message_text(action, INSTR)
    # Single user text → force verbatim
    assert out["action"] == "type"
    assert out["text"] == "hi baby"
    assert out["_text_source"] == "forced_user_or_bank"


def test_enforce_rejects_invented_text_with_multi_bank():
    job = {
        "message_bank": ["hey there", "what's up", "good morning"],
    }
    action = {
        "action": "type",
        "text": "I rewrote this in a cooler way",
        "reason": "Type message",
        "planner": "llm",
    }
    out = enforce_message_text(
        action,
        "tinder message alex and say hey there",  # user text also allowed
        job=job,
    )
    # User text "hey there" is unique from instruction — forced
    assert out["action"] == "type"
    assert out["text"] == "hey there"


def test_enforce_fails_when_no_allow_list_for_messaging():
    action = {"action": "type", "text": "AI invented opener", "reason": "Type message"}
    out = enforce_message_text(action, "message someone on whatsapp")
    assert out["action"] == "fail"
    assert "guard" in out["reason"].lower() or "bank" in out["reason"].lower()


def test_contact_typing_not_guarded_as_message_body():
    action = {
        "action": "type",
        "text": "Precious Achalugo",
        "reason": "Type contact 'Precious Achalugo' (whatsapp heuristic)",
    }
    out = enforce_message_text(action, INSTR)
    assert out["action"] == "type"
    assert out["text"] == "Precious Achalugo"
    assert out["_text_source"] == "contact_or_search"


def test_bank_entry_allowed():
    job = {"selected_message": "what's cooking?"}
    allowed = allowed_message_texts("send a hinge message to Sam", job=job)
    assert "what's cooking?" in allowed
    out = enforce_message_text(
        {"action": "type", "text": "what's cooking?", "reason": "Type message"},
        "hinge message Sam and say what's cooking?",
        job=job,
    )
    assert out["text"] == "what's cooking?"


def test_quoted_text_excludes_bank():
    job = {"message_bank": ["hey there", "what's up"], "selected_message": "hey there"}
    allowed = allowed_message_texts(
        'message "hello pretty lady" to 3 new profiles', job=job
    )
    assert allowed == ["hello pretty lady"]
    out = enforce_message_text(
        {"action": "type", "text": "hey there", "reason": "Type message"},
        'message "hello pretty lady" to 3 new profiles on Hily',
        job=job,
    )
    assert out["action"] == "type"
    assert out["text"] == "hello pretty lady"


def test_plan_llm_type_is_sanitized(monkeypatch):
    tree = (
        '<hierarchy packages="com.whatsapp"><w p="com.whatsapp">'
        '<n e="1" h="Type a message" xy="480,2280"/>'
        '<n d="Send" c="1" xy="1000,2280"/>'
        "</w></hierarchy>"
    )

    def fake_openai(*_a, **_k):
        return (
            '{"action":"type","text":"Heyy baby I miss you so much 💕",'
            '"reason":"compose a sweet message"}'
        )

    monkeypatch.setattr("backend.cloud_agent._call_openai", fake_openai)
    monkeypatch.setattr(
        "backend.cloud_agent._call_gemini",
        lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("skip")),
    )
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    # Bypass DM heuristic so LLM path runs
    monkeypatch.setattr(
        "backend.cloud_agent._heuristic_dm_send", lambda *_a, **_k: None
    )
    monkeypatch.setattr(
        "backend.cloud_agent._heuristic_messaging_send", lambda *_a, **_k: None
    )

    action = plan_next_action(
        INSTR,
        tree,
        [
            "Opened WhatsApp",
            "tap search",
            'type("Precious Achalugo") — Type contact',
            "tap matching contact",
            "Focus compose Message field",
        ],
        package="com.whatsapp",
    )
    assert action["action"] == "type"
    assert action["text"] == "hi baby"
    assert action.get("_text_source") in (
        "forced_user_or_bank",
        "exact_allow",
        "casefold_allow",
    )


def test_strip_em_en_dashes_natural_punctuation():
    assert (
        strip_em_en_dashes("Totally optional — no pressure either way.")
        == "Totally optional, no pressure either way."
    )
    assert (
        strip_em_en_dashes("No worries — would Snapchat be easier instead?")
        == "No worries, would Snapchat be easier instead?"
    )
    assert strip_em_en_dashes("Short (1–3 sentences).") == "Short (1-3 sentences)."
    assert not contains_em_en_dash(strip_em_en_dashes("a — b – c — d"))


def test_enforce_strips_em_dash_from_outgoing_type():
    action = {
        "action": "type",
        "text": "hey there — how are you",
        "reason": "Type message",
    }
    out = enforce_message_text(
        action,
        'message "hey there — how are you" to 3 new profiles on Hily',
    )
    assert out["action"] == "type"
    assert out["text"] == "hey there, how are you"
    assert not contains_em_en_dash(out["text"])


def test_dating_job_with_saved_library_rejects_file_defaults():
    """Guard must not auto-allow config/dating_openers.json when saved lib exists."""
    job = {
        "dating_run": True,
        "dating_app": "co.hinge.app",
        "opener_library": {
            "templates": [
                {
                    "id": "m1",
                    "text": "mac only saved line",
                    "bucket": "any",
                    "enabled": True,
                }
            ]
        },
        "state": {},
    }
    allowed = allowed_message_texts("send 5 first contact messages on hinge", job=job)
    assert "mac only saved line" in allowed
    # File / CORE defaults must not sneak in
    assert "hey how are you" not in {a.lower() for a in allowed}
    assert "hello pretty lady" not in {a.lower() for a in allowed}
    out = enforce_message_text(
        {
            "action": "type",
            "text": "hello pretty lady",
            "reason": "Type message",
        },
        "send 5 first contact messages on hinge",
        job=job,
    )
    assert out["action"] in ("type", "fail")
    if out["action"] == "type":
        assert out["text"] == "mac only saved line"
    else:
        assert "guard" in out["reason"].lower() or "bank" in out["reason"].lower()


def test_dating_job_without_saved_library_rejects_unsaved_defaults():
    job = {
        "dating_run": True,
        "dating_app": "com.hily.app",
        "opener_library": {"templates": []},
        "state": {"no_saved_templates": True},
    }
    allowed = allowed_message_texts("fixed hily message 5 likes 30", job=job)
    assert "hey how are you" not in {a.lower() for a in allowed}
    assert "hello pretty lady" not in {a.lower() for a in allowed}
    out = enforce_message_text(
        {"action": "type", "text": "hey how are you", "reason": "Type message"},
        "fixed hily message 5 likes 30",
        job=job,
    )
    assert out["action"] == "fail"


def test_guard_allows_custom_saved_template_via_agent_state():
    """Yubo/Tagged type path: custom lines must pass when state has the library."""
    from backend.message_text_guard import guard_job_from_agent_state

    custom = "mac custom e12 opener for yubo"
    agent_state = {
        "opener_library": {
            "templates": [
                {
                    "id": "e12",
                    "text": custom,
                    "bucket": "evening",
                    "enabled": True,
                },
                {
                    "id": "t_mx0y",
                    "text": "another mac saved line",
                    "bucket": "any",
                    "enabled": True,
                },
            ]
        }
    }
    job = guard_job_from_agent_state(agent_state)
    assert job.get("dating_run") is True
    out = enforce_message_text(
        {"action": "type", "text": custom, "reason": "Type Direct box"},
        "send 5 first contact messages on yubo",
        job=job,
    )
    assert out["action"] == "type"
    assert out["text"] == custom
    assert out.get("_text_source") in ("exact_allow", "casefold_allow")


def test_guard_without_job_still_rejects_custom_saved_line():
    """Regression doc: bare enforce (pre-fix) rejected custom templates."""
    custom = "mac custom e12 opener for yubo"
    out = enforce_message_text(
        {"action": "type", "text": custom, "reason": "Type Direct box"},
        "send 5 first contact messages on yubo",
        job={},
    )
    assert out["action"] == "fail"
