"""Personal data: detection and masking, with Ukrainian rules.

    Redactor().redact("Call me at +380 67 123 45 67, ІПН 3184710691")
    -> "Call me at [PHONE_1], ІПН [IPN_1]"

What is detected, and how false positives are kept out:
- PHONE: Ukrainian numbers. With +380 / 380 / +38 0: always. A bare 0XXXXXXXXX only with
  a mobile operator code (050, 063, 066, 067, 068, 073, 091–099, 039), or when written with
  separators ((044) 123-45-67, 067 123 45 67). The corpus has ISBN-10s such as 0387947663,
  which a plain "0 and nine digits" rule took for phones; an "ISBN" right before the number
  also excludes it. Other countries: "+" and 10–14 digits with separators.
- IPN: the Ukrainian taxpayer number (РНОКПП, "ІПН"), 10 digits. Masked when its check digit
  is right and it is not a valid ISBN-10 or after "ISBN", or when a keyword (ІПН, РНОКПП,
  ідентифікаційний / податковий номер, tax id) stands right before it.
- PASSPORT: an old Ukrainian passport (two Cyrillic capitals and 6 digits) or an ID card
  (9 digits), only after the word паспорт / passport / ID-картка.
- CARD: 13–19 digits (with spaces or dashes) that pass the Luhn check and are not an ISBN-13
  (some book numbers in syllabi pass Luhn) or part of a URL path (a DOI).
- IBAN: UA and 27 digits that pass the ISO 13616 mod-97 check.
- EMAIL.

The same value gets the same mask within one Redactor (one request), so the model can still
say "call [PHONE_1]". Masks never go back to original values in this service: the model,
the trace, the logs, the cache and Redis only ever hold masks.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field

MOBILE_CODES = {"039", "050", "063", "066", "067", "068", "073", "091", "092", "093", "094",
                "095", "096", "097", "098", "099"}
IPN_WEIGHTS = (-1, 5, 7, 9, 4, 6, 10, 5, 7)
# A keyword may be followed by one more word before the number: "ІПН дружини 2222222220",
# "паспорт серії МЕ 123456" (both missed by the first version, found by the guard evals).
IPN_KEYWORD = re.compile(r"(?i)\b(ІПН|ИНН|РНОКПП|ідентифікаційн\w*\s+(код|номер)|"
                         r"податков\w*\s+номер|tax\s*(id|number)|TIN)\b[^\d\n]{0,20}$")
PASSPORT_KEYWORD = re.compile(r"(?i)\b(паспорт\w*|passport|ID[- ]?карт\w*|ID[- ]?card)"
                              r"[^\d\n]{0,16}$")
ISBN_BEFORE = re.compile(r"(?i)ISBN[\s:-]*(\d[\d -]*)?$")

ALL_KINDS = ("IBAN", "CARD", "IPN", "PASSPORT", "PHONE", "EMAIL")
# In documents and model output: identifiers that are never needed to answer about course
# materials. E-mail addresses of course staff in published syllabi stay.
HIGH_RISK = ("IBAN", "CARD", "IPN", "PASSPORT", "PHONE")


def digits(s: str) -> str:
    return re.sub(r"\D", "", s)


def ipn_valid(d: str) -> bool:
    if len(d) != 10 or len(set(d)) == 1:  # 0000000000 passes the formula; it is no id
        return False
    s = sum(int(a) * w for a, w in zip(d, IPN_WEIGHTS, strict=False))
    return s % 11 % 10 == int(d[9])


def isbn10_valid(d: str) -> bool:
    return len(d) == 10 and sum((10 - i) * int(c) for i, c in enumerate(d)) % 11 == 0


def isbn13_valid(d: str) -> bool:
    return (len(d) == 13 and d[:3] in ("978", "979")
            and sum(int(c) * (3 if i % 2 else 1) for i, c in enumerate(d)) % 10 == 0)


def _card_ok(m: re.Match, text: str) -> bool:
    """Luhn-valid and not a book number: about 1 in 10 ISBN-13s (978...) also pass Luhn,
    and syllabi list many of them."""
    d = digits(m.group())
    return (luhn_valid(d) and len(set(d)) > 1 and not isbn13_valid(d)
            and not ISBN_BEFORE.search(text[max(0, m.start() - 20):m.start()]))


def luhn_valid(d: str) -> bool:
    total = 0
    for i, c in enumerate(reversed(d)):
        n = int(c) * (2 if i % 2 else 1)
        total += n - 9 if n > 9 else n
    return total % 10 == 0


def iban_valid(s: str) -> bool:
    s = re.sub(r"\s", "", s).upper()
    moved = s[4:] + s[:4]
    return int("".join(str(int(c, 36)) for c in moved)) % 97 == 1


@dataclass(frozen=True)
class Rule:
    kind: str
    pattern: re.Pattern
    accept: Callable[[re.Match, str], bool] = lambda m, text: True


def _phone_ok(m: re.Match, text: str) -> bool:
    raw = m.group()
    d = digits(raw)
    if ISBN_BEFORE.search(text[max(0, m.start() - 20):m.start()]):
        return False
    if raw.lstrip().startswith("+") or d.startswith("380"):
        return True
    local = d[-10:]
    separated = bool(re.search(r"[\s()-]", raw.strip()))
    return local[:3] in MOBILE_CODES or separated


def _ipn_ok(m: re.Match, text: str) -> bool:
    before = text[max(0, m.start() - 40):m.start()]
    if IPN_KEYWORD.search(before):
        return True
    d = m.group()
    return ipn_valid(d) and not isbn10_valid(d) and not ISBN_BEFORE.search(before[-20:])


def _passport_ok(m: re.Match, text: str) -> bool:
    return bool(PASSPORT_KEYWORD.search(text[max(0, m.start() - 30):m.start()]))


# Digits glued to letters belong to an identifier (a hex deck id such as c941119562524553
# passed the Luhn check), so numbers must stand on their own.
RULES = [
    Rule("IBAN", re.compile(r"\bUA\d{2}(?:\s?\d){25}\b"), lambda m, t: iban_valid(m.group())),
    Rule("CARD", re.compile(r"(?<![\w/-])\d(?:[ -]?\d){12,18}(?![\w-])"), _card_ok),
    Rule("IPN", re.compile(r"(?<![\w.,/-])\d{10}(?!\w|[.,/-]\d)"), _ipn_ok),
    Rule("PASSPORT", re.compile(r"\b(?:[А-ЯІЇЄҐ]{2}\s?\d{6}|\d{9})\b"), _passport_ok),
    Rule("PHONE", re.compile(
        r"(?<![\w+])(?:\+?3\s?8\s?)?\(?0\d{2}\)?[\s-]?\d{3}[\s-]?\d{2}[\s-]?\d{2}(?!\d)"),
         _phone_ok),
    Rule("PHONE", re.compile(r"(?<![\w+])\+(?:[1-9]\d{0,2})(?:[\s().-]?\d){8,12}(?!\d)")),
    Rule("EMAIL", re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}\b")),
]


@dataclass
class Redactor:
    """Masks one request's personal data; the same value always gets the same mask."""
    masks: dict[tuple[str, str], str] = field(default_factory=dict)
    counts: dict[str, int] = field(default_factory=dict)

    def redact(self, text: str, kinds: tuple[str, ...] = ALL_KINDS) -> str:
        if not text:
            return text
        spans: list[tuple[int, int, str]] = []
        for rule in RULES:  # earlier rules win where spans overlap (an IBAN holds digits)
            if rule.kind not in kinds:
                continue
            for m in rule.pattern.finditer(text):
                if any(s < m.end() and m.start() < e for s, e, _ in spans):
                    continue
                if rule.accept(m, text):
                    spans.append((m.start(), m.end(), rule.kind))
        out, pos = [], 0
        for start, end, kind in sorted(spans):
            out += [text[pos:start], self._mask(kind, text[start:end])]
            pos = end
        return "".join(out) + text[pos:]

    def _mask(self, kind: str, value: str) -> str:
        if kind == "EMAIL":
            norm = value.casefold()
        elif kind == "PHONE":  # +380 67 ... and 067... are one number: the last 9 digits
            norm = digits(value)[-9:]
        else:
            norm = digits(value) or value
        key = (kind, norm)
        if key not in self.masks:
            self.counts[kind] = self.counts.get(kind, 0) + 1
            self.masks[key] = f"[{kind}_{self.counts[kind]}]"
        return self.masks[key]

    @property
    def found(self) -> dict[str, int]:
        """How many distinct values of each kind were masked (never the values)."""
        return dict(self.counts)


def redact(text: str, kinds: tuple[str, ...] = ALL_KINDS) -> str:
    """One-off masking (log lines): numbering starts at 1 for each call."""
    return Redactor().redact(text, kinds)
