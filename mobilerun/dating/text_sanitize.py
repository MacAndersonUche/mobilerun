"""Normalize dating message / persona text (no em or en dashes)."""

from __future__ import annotations

import re

# Em dash U+2014 / en dash U+2013 — never type these into dating apps.
_EM_DASH = "\u2014"
_EN_DASH = "\u2013"
_DASH_CHARS = (_EM_DASH, _EN_DASH)


def contains_em_en_dash(text: str) -> bool:
    """True when text still has an em or en dash."""
    if not text:
        return False
    return any(ch in text for ch in _DASH_CHARS)


def strip_em_en_dashes(text: str) -> str:
    """Replace em/en dashes with natural ASCII punctuation.

    Spaced clause breaks (`` — `` / `` – ``) become ``, ``. Digit ranges
    like ``1–3`` become ``1-3``. Any remaining dash characters become ``, ``.
    """
    if not text or not contains_em_en_dash(text):
        return text or ""
    s = text
    for dash in _DASH_CHARS:
        s = s.replace(f" {dash} ", ", ")
    s = re.sub(rf"(\d)\s*[{_EM_DASH}{_EN_DASH}]\s*(\d)", r"\1-\2", s)
    s = s.replace(_EM_DASH, ", ").replace(_EN_DASH, ", ")
    s = re.sub(r"\s+,", ",", s)
    s = re.sub(r",{2,}", ",", s)
    s = re.sub(r"[ \t]{2,}", " ", s)
    if text == text.strip():
        return s.strip()
    return s
