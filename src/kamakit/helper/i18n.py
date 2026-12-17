"""The Helper in English or French (as the site, ADR 0014): its own text is written in English in the code and passed through
`t("English {name}", name=...)`; the French is in i18n_fr.py, keyed by the English. A missing entry shows the English.
`N_("English")` marks a text that is kept and translated later with `t(text)` (a table of labels).

Which language: the player's choice in Settings ("lang" in the overlay's config: "auto", "en" or "fr"). Automatic is the language of the
KamaKit account the Helper is linked to (`lang` of /api/me, the language the account last used the site in); without one, the Windows
display language (French when it is a French one), else English. Every request to the site says the language (`X-Lang`), so the
site's answers (quest steps, item names) come back in it. No Windows and no tkinter here: tested anywhere.
"""

import sys

from kamakit.helper.i18n_fr import FR


def N_(english: str) -> str:
    """Marks a text for translation where it is written; `t(text)` translates it where it is shown."""
    return english


CHOICES = ("auto", "en", "fr")
LANGS = ("en", "fr")
CHOICE_LABELS = {"auto": N_("Automatic (account language)"), "en": "English", "fr": "Français"}   # the language names stay in their own language

_choice = "auto"
_account: str | None = None   # the linked account's language, once /api/me said it
_system: str | None = None    # Windows' display language, read once
listeners: list = []          # called (from any thread, no tkinter there) when the language changes: the tray's tooltip, the guide asked again


def resolve(choice: str, account: str | None, system: str | None) -> str:
    """The language to use: the choice, else (automatic) the account's, else the system's, else English."""
    if choice in LANGS:
        return choice
    for lang in (account, system):
        if lang in LANGS:
            return lang
    return "en"


def windows_language() -> str:
    """'fr' when Windows' display language is a French one, else 'en'. Other systems: 'en' (the Helper is a Windows program)."""
    if sys.platform != "win32":
        return "en"
    try:
        import ctypes
        import locale
        lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        name = locale.windows_locale.get(lang_id, "")
        return "fr" if name.lower().startswith("fr") or (lang_id & 0x3FF) == 0x0C else "en"   # 0x0C: LANG_FRENCH
    except Exception:   # noqa: BLE001 - no answer is English
        return "en"


def system() -> str:
    global _system
    if _system is None:
        _system = windows_language()
    return _system


def current() -> str:
    """'en' or 'fr': the language the Helper speaks right now."""
    return resolve(_choice, _account, system())


def choice() -> str:
    return _choice


def set_choice(value: str, save: bool = True) -> None:
    """The player's choice from Settings; kept in the overlay's config."""
    global _choice
    before = current()
    _choice = value if value in CHOICES else "auto"
    _changed(before)
    if save:
        from kamakit.helper.overlay import mapping
        mapping.update_config({"lang": _choice})


def set_account(lang) -> None:
    """The linked account's language (/api/me `lang`: 'en', 'fr' or None)."""
    global _account
    before = current()
    _account = lang if lang in LANGS else None
    _changed(before)


def _changed(before: str) -> None:
    if current() != before:
        for listener in list(listeners):
            try:
                listener()
            except Exception:   # noqa: BLE001 - a listener's trouble is not the caller's
                pass


def load(config: dict) -> None:
    """The saved choice, from the overlay's config (mapping.load_config())."""
    set_choice(config.get("lang") if isinstance(config, dict) else None, save=False)


def add(french: dict[str, str]) -> None:
    """More French, from an extension (helper/extensions.py)."""
    FR.update(french)


def t(english: str, **values) -> str:
    text = FR.get(english, english) if current() == "fr" else english
    return text.format(**values) if values else text


def number(value) -> str:
    """A whole number with its thousands apart: 187,603 in English, 187 603 in French (a no-break space)."""
    text = f"{round(value):,}"
    return text.replace(",", " ") if current() == "fr" else text


def headers() -> dict:
    """What every request to the site carries: the language its answer should be in."""
    return {"X-Lang": current()}
