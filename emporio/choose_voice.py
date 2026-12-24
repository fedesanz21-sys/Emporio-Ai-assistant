"""Hear the Mac's voices and pick Emporio's. Started by choose_voice.command."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from . import leo
from .config import ROOT, settings
from .voice import _NOVELTY, mac_voices, pick_mac_voice

ACCENTS = {
    "en_US": "American", "en_GB": "British", "en_AU": "Australian", "en_IE": "Irish",
    "en_IN": "Indian", "en_ZA": "South African", "en_SC": "Scottish", "en_NZ": "New Zealand",
    "es_ES": "Spain", "es_MX": "Mexico", "es_AR": "Argentina", "es_CO": "Colombia",
    "es_CL": "Chile", "es_US": "US Spanish",
}
SAMPLE = {
    False: "Hey {user}, I'm {name}. Want me to sound like this?",
    True: "Hola {user}, soy {name}. ¿Quieres que suene así?",
}


def _base(name: str) -> str:
    return re.sub(r"\s*\(.*\)", "", name).strip()


def _quality(name: str) -> int:
    low = name.lower()
    return 0 if "premium" in low else 1 if "enhanced" in low else 2


def candidates(spanish: bool, voices: list[tuple[str, str]] | None = None) -> list[tuple[str, str]]:
    """Installed voices for one language, the most natural first. No joke voices."""
    voices = mac_voices() if voices is None else voices
    prefix = "es" if spanish else "en"
    found = [(n, loc) for n, loc in voices
             if loc.lower().startswith(prefix) and _base(n).lower() not in _NOVELTY]
    return sorted(found, key=lambda v: (_quality(v[0]), v[0].lower()))


def describe(name: str, locale: str) -> str:
    kind = ["most natural", "natural", "basic"][_quality(name)]
    return f"{name}  ({ACCENTS.get(locale, locale)}, {kind})"


def play(name: str, spanish: bool, number: int) -> None:
    line = SAMPLE[spanish].format(user=settings.user_name, name=settings.assistant_name)
    word = "Número" if spanish else "Number"
    try:
        subprocess.run(["say", "-v", name, f"{word} {number}. {line}"], timeout=30)
    except (OSError, subprocess.SubprocessError):
        print(f"     (couldn't play {name})")


def save(updates: dict[str, str], env: Path) -> None:
    """Set these KEY=value lines in .env, keeping everything else exactly as it was."""
    text = env.read_text(encoding="utf-8") if env.exists() else ""
    for key, value in updates.items():
        line = f"{key}={value}"
        pattern = re.compile(rf"(?m)^{re.escape(key)}=.*$")
        if pattern.search(text):
            text = pattern.sub(lambda _: line, text, count=1)
        else:
            text = (text.rstrip("\n") + "\n" if text else "") + line + "\n"
    env.write_text(text, encoding="utf-8")


def choose(spanish: bool, ask=input) -> str | None:
    voices = candidates(spanish)
    language = "Spanish" if spanish else "English"
    if not voices:
        print(f"  No {language} voices are installed on this Mac.")
        return None
    print(f"\n  {language} voices (listen to each one):\n")
    for i, (name, loc) in enumerate(voices, 1):
        print(f"  {i:>2}. {describe(name, loc)}")
        play(name, spanish, i)
    while True:
        print()
        answer = ask("  Type the number you like and press Enter.\n"
                     "  (h and a number hears one again, like h3. Just Enter keeps the current voice.)\n"
                     "  > ").strip().lower()
        if not answer:
            return None
        again = re.fullmatch(r"h\s*(\d+)", answer)
        if again and 1 <= int(again.group(1)) <= len(voices):
            k = int(again.group(1))
            play(voices[k - 1][0], spanish, k)
            continue
        if answer.isdigit() and 1 <= int(answer) <= len(voices):
            return voices[int(answer) - 1][0]
        print("  That isn't one of the numbers.")


def main(ask=input) -> int:
    print("\n  EMPORIO  |  Choose his voice")
    print("  ---------------------------")
    print("  Tip: more natural voices are free in System Settings > Accessibility >")
    print("  Spoken Content > System voice > Manage Voices. Download any with")
    print("  (Enhanced) or (Premium), then run this again. (Siri voices can't be used.)")
    print("  To go back to Leo, his normal voice: put VOICE_ENGINE=auto in edit_settings.command.")
    try:
        if leo.on():
            print("\n  Right now he speaks as Leo.")
        else:
            print(f"\n  Right now he speaks English as {pick_mac_voice(False) or 'the online voice'}"
                  f" and Spanish as {pick_mac_voice(True) or 'the online voice'}.")
    except Exception:
        pass
    updates: dict[str, str] = {}
    english = choose(False, ask)
    if english:
        updates["MAC_VOICE"] = english
    if ask("\n  Change his Spanish voice too? (y/n) ").strip().lower().startswith(("y", "s")):
        spanish = choose(True, ask)
        if spanish:
            updates["MAC_VOICE_ES"] = spanish
    if not updates:
        print("\n  Nothing changed.")
        return 1
    updates["VOICE_ENGINE"] = "mac"  # otherwise Leo keeps talking
    save(updates, ROOT / ".env")
    print("\n  Saved: " + ", ".join(f"{k}={v}" for k, v in updates.items() if k != "VOICE_ENGINE"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
