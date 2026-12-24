"""Turns written text into the words a voice should say: "9:41 AM", "23°C" and "€12.50"
become plain words. Leo reads letters, not symbols, so he needs them spelled out."""

from __future__ import annotations

import re

_EN = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
       "fifteen sixteen seventeen eighteen nineteen").split()
_EN_TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()
_ES = ("cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince "
       "dieciséis diecisiete dieciocho diecinueve veinte veintiuno veintidós veintitrés veinticuatro "
       "veinticinco veintiséis veintisiete veintiocho veintinueve").split()
_ES_TENS = "_ _ _ treinta cuarenta cincuenta sesenta setenta ochenta noventa".split()
_ES_HUNDREDS = ("_ ciento doscientos trescientos cuatrocientos quinientos seiscientos setecientos "
                "ochocientos novecientos").split()

# Names Leo would say wrong. "Fede" is FEH-deh, not "feed".
_NAMES = {"fede": "Feddé"}


def _en(n: int) -> str:
    if n < 20:
        return _EN[n]
    if n < 100:
        return _EN_TENS[n // 10] + (f"-{_EN[n % 10]}" if n % 10 else "")
    if n < 1000:
        return f"{_EN[n // 100]} hundred" + (f" and {_en(n % 100)}" if n % 100 else "")
    for size, word in ((10**9, "billion"), (10**6, "million"), (1000, "thousand")):
        if n >= size:
            return f"{_en(n // size)} {word}" + (f" {_en(n % size)}" if n % size else "")
    raise ValueError(n)


def _es(n: int) -> str:
    if n < 30:
        return _ES[n]
    if n < 100:
        return _ES_TENS[n // 10] + (f" y {_ES[n % 10]}" if n % 10 else "")
    if n == 100:
        return "cien"
    if n < 1000:
        return _ES_HUNDREDS[n // 100] + (f" {_es(n % 100)}" if n % 100 else "")
    if n < 10**6:
        head = "mil" if n < 2000 else f"{_es_before_noun(n // 1000)} mil"
        return head + (f" {_es(n % 1000)}" if n % 1000 else "")
    head = "un millón" if n < 2 * 10**6 else f"{_es_before_noun(n // 10**6)} millones"
    return head + (f" {_es(n % 10**6)}" if n % 10**6 else "")


def _es_before_noun(n: int) -> str:
    """"veintiún mil", "un euro": uno loses its o before a noun."""
    words = _es(n)
    if words.endswith("veintiuno"):
        return words[:-9] + "veintiún"
    return words[:-1] if words.endswith("uno") else words


def _whole(n: int, spanish: bool) -> str:
    return _es(n) if spanish else _en(n)


def _number(raw: str, spanish: bool) -> str:
    """"1,250" and "3.5" (or "1.250" and "3,5" in Spanish) as words."""
    if spanish and re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", raw):
        raw = raw.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", raw):
        raw = raw.replace(",", "")
    else:
        raw = raw.replace(",", ".")
    whole, _, part = raw.partition(".")
    if len(whole) > 12 or (len(whole) > 1 and whole[0] == "0"):  # a code or a phone number
        words = " ".join(_whole(int(d), spanish) for d in whole)
    elif not spanish and not part and re.fullmatch(r"(19|20)\d\d", raw) and raw[1:3] != "00":
        a, b = int(raw[:2]), int(raw[2:])  # a year
        words = f"{_en(a)} " + ("hundred" if b == 0 else f"oh {_en(b)}" if b < 10 else _en(b))
    else:
        words = _whole(int(whole), spanish)
    if part:
        words += (" coma " if spanish else " point ") + " ".join(_whole(int(d), spanish) for d in part)
    return words


_NUM = r"\d+(?:[.,]\d+)*"
_MONEY = {"€": ("euro", "euros", "euro", "euros"), "$": ("dollar", "dollars", "dólar", "dólares"),
          "£": ("pound", "pounds", "libra", "libras")}


def _money(sign: str, raw: str, spanish: bool, scale: str = "") -> str:
    one, many = _MONEY[sign][2:] if spanish else _MONEY[sign][:2]
    if scale:
        return f"{_number(raw, spanish)} {scale} {'de ' if spanish else ''}{many}"
    cents = re.fullmatch(r"(.*\d)[.,](\d\d)", raw)
    whole = re.sub(r"[.,]", "", cents.group(1) if cents else raw)
    if not cents and re.fullmatch(r"\d+[.,]\d{1,2}|\d+[.,]\d{4,}", raw):  # like 0.0412
        return f"{_number(raw, spanish)} {many}"
    n = int(whole)
    count = _es_before_noun(n) if spanish else _whole(n, spanish)
    if spanish and sign == "£":
        count = "una" if n == 1 else count
    out = f"{count} {one if n == 1 else many}"
    if cents and int(cents.group(2)):
        out += (" con " if spanish else " ") + _whole(int(cents.group(2)), spanish)
    return out


def _time(m: re.Match, spanish: bool) -> str:
    hour, minute, half = int(m.group(1)), int(m.group(2)), (m.group(3) or "").lower()[:1]
    if hour > 23 or minute > 59:
        return m.group(0)
    if spanish:
        words = "una" if hour == 1 else _es(hour)
        words += f" y {_es(minute)}" if minute else ""
        return words + {"a": " de la mañana", "p": " de la tarde", "": ""}[half]
    words = _en(hour)
    if minute:
        words += f" oh {_en(minute)}" if minute < 10 else f" {_en(minute)}"
    elif not half:
        words += " o'clock" if 0 < hour < 13 else " hundred"
    return words + {"a": " ay em", "p": " pee em", "": ""}[half]


def spoken(text: str, spanish: bool = False) -> str:
    es = spanish
    # Emoji and other pictures have no sound.
    text = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D]", "", text)
    text = text.replace("’", "'").replace("—", ", ").replace("–", "-")
    text = re.sub(r"\b(\d{1,2}):(\d{2})(?::\d{2})?(?:\s*([ap])(?:\.\s?m\.|m\b))?",
                  lambda m: _time(m, es), text, flags=re.I)
    if not es:
        text = re.sub(r"\b(\d{1,2})\s*([ap])(?:\.\s?m\.|m\b)",
                      lambda m: f"{_en(int(m.group(1)))} {'ay' if m.group(2).lower() == 'a' else 'pee'} em",
                      text, flags=re.I)
    scale = r"(?:\s*(million|billion|thousand|millones|mil)\b)?"
    text = re.sub(rf"([€$£])\s?({_NUM}){scale}", lambda m: _money(m[1], m[2], es, m[3] or ""), text)
    text = re.sub(rf"({_NUM}){scale}\s?([€$£])", lambda m: _money(m[3], m[1], es, m[2] or ""), text)
    minus = "menos " if es else "minus "
    text = re.sub(r"(?<![\w.])[-−](?=\d)", minus, text)
    text = re.sub(r"\s?°\s?C\b|\s?º\s?C\b|\s?°(?!\s?F)", " grados" if es else " degrees", text)
    text = re.sub(r"\s?°\s?F\b", " grados Fahrenheit" if es else " degrees Fahrenheit", text)
    text = re.sub(r"\s?%", " por ciento" if es else " percent", text)
    text = re.sub(r"\bkm/h\b", "kilómetros por hora" if es else "kilometers per hour", text)
    text = re.sub(r"\s?&\s?", " y " if es else " and ", text)
    # "2-1", "18-23 degrees"; not dates or phone numbers.
    text = re.sub(r"(?<![\d-])(\d{1,3})\s?-\s?(\d{1,3})(?![\d-])", rf"\1 {'a' if es else 'to'} \2", text)
    if not es:
        text = re.sub(r"\b(\d{1,2})(st|nd|rd|th)\b", lambda m: _ordinal(int(m[1])), text)
    for name, sound in _NAMES.items():
        text = re.sub(rf"\b{name}\b", sound, text, flags=re.I)
    text = re.sub(rf"(?<![\w]){_NUM}(?![\w])", lambda m: _number(m[0], es), text)
    return re.sub(r"\s+", " ", text).strip()


_ORDINALS = {"one": "first", "two": "second", "three": "third", "five": "fifth", "eight": "eighth",
             "nine": "ninth", "twelve": "twelfth"}


def _ordinal(n: int) -> str:
    head, dash, last = _en(n).rpartition("-")
    last = _ORDINALS.get(last) or (last[:-1] + "ieth" if last.endswith("y") else last + "th")
    return head + dash + last
