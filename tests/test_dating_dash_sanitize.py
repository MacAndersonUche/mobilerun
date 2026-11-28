"""Em/en dash normalisation for dating persona, openers, and date-flow text."""

from __future__ import annotations

from mobilerun.dating.date_flow import (
    DEFAULT_CONTACT_ASK_SNAPCHAT,
    DEFAULT_CONTACT_ASK_WHATSAPP,
    DEFAULT_REPLY_PERSONA,
    DateFlowConfig,
    build_contact_ask_text,
    build_invite_text,
)
from mobilerun.dating.openers import OpenerTemplate
from mobilerun.dating.text_sanitize import contains_em_en_dash, strip_em_en_dashes


def test_shipped_defaults_have_no_em_en_dashes():
    for text in (
        DEFAULT_REPLY_PERSONA,
        DEFAULT_CONTACT_ASK_WHATSAPP,
        DEFAULT_CONTACT_ASK_SNAPCHAT,
        build_contact_ask_text(DateFlowConfig(), "whatsapp"),
        build_contact_ask_text(DateFlowConfig(), "snapchat"),
        build_invite_text(DateFlowConfig(), distance_miles=12),
        build_invite_text(DateFlowConfig(), distance_miles=80),
    ):
        assert not contains_em_en_dash(text), text


def test_date_flow_clamp_migrates_saved_dashes():
    cfg = DateFlowConfig.from_dict(
        {
            "reply_persona_prompt": (
                "Keep replies warm and genuine — get to know her (1–3 sentences)."
            ),
            "contact_ask_whatsapp_text": (
                "Would it be easier to chat on WhatsApp? "
                "Totally optional — no pressure either way."
            ),
            "contact_ask_snapchat_text": (
                "No worries — would Snapchat be easier instead?"
            ),
        }
    )
    assert not contains_em_en_dash(cfg.reply_persona_prompt)
    assert "genuine, get to know" in cfg.reply_persona_prompt.lower()
    assert "1-3" in cfg.reply_persona_prompt
    assert cfg.contact_ask_whatsapp_text == (
        "Would it be easier to chat on WhatsApp? "
        "Totally optional, no pressure either way."
    )
    assert "No worries, would Snapchat" in cfg.contact_ask_snapchat_text
    assert not contains_em_en_dash(cfg.contact_ask_whatsapp_text)
    assert not contains_em_en_dash(cfg.contact_ask_snapchat_text)


def test_opener_template_from_dict_strips_dashes():
    t = OpenerTemplate.from_dict(
        {
            "id": "x1",
            "text": "hey — how are you",
            "bucket": "any",
            "enabled": True,
        }
    )
    assert t.text == "hey, how are you"
    assert strip_em_en_dashes("public place — café") == "public place, café"
