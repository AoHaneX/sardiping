"""Minimal localisation shared by every ReefKit app: the French source text is the key.

``tr("Accueil")`` returns the French text unless the active language has a catalogue entry.
To add English, fill ``CATALOGUES["en"]`` (French text -> English text) and call ``set_language("en")``.
"""

from __future__ import annotations

CATALOGUES: dict[str, dict[str, str]] = {"fr": {}, "en": {}}
SUPPORTED_LANGUAGES = {"fr": "Français", "en": "English (partiel)"}
_language = "fr"


def set_language(code: str) -> None:
    global _language
    _language = code if code in CATALOGUES else "fr"


def language() -> str:
    return _language


def tr(text: str) -> str:
    return CATALOGUES.get(_language, {}).get(text, text)
