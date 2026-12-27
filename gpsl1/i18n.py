"""Small, per-context translations shared by the CLI and desktop UI."""

from contextvars import ContextVar

language = ContextVar("gpsl1_language", default="en")


def tr(en: str, zh: str) -> str:
    return zh if language.get() == "zh" else en
