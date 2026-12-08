import re

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PAN = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
AADHAAR = re.compile(r"\b\d{4}\s\d{4}\s\d{4}\b")
PHONE = re.compile(
    r"(?<![\w+])(?:\+\d{1,3}[\s-]?)?(?:\d{5}[\s-]?\d{5}|\(?\d{3}\)?[\s-]\d{3}[\s-]\d{4})(?!\w)")

PATTERNS = [("EMAIL", EMAIL), ("PAN", PAN), ("ID", AADHAAR), ("PHONE", PHONE)]


def mask_pii(text: str) -> tuple[str, dict[str, str]]:
    """Replace emails, phones and ID numbers with placeholders like [EMAIL_1]."""
    mapping: dict[str, str] = {}
    counters: dict[str, int] = {}

    def placeholder(kind: str, value: str) -> str:
        for ph, original in mapping.items():
            if original == value:
                return ph
        counters[kind] = counters.get(kind, 0) + 1
        ph = f"[{kind}_{counters[kind]}]"
        mapping[ph] = value
        return ph

    for kind, pattern in PATTERNS:
        text = pattern.sub(lambda m, k=kind: placeholder(k, m.group(0)), text)
    return text, mapping


def unmask_text(text: str | None, mapping: dict[str, str]) -> str | None:
    if text is None:
        return None
    for ph, original in mapping.items():
        text = text.replace(ph, original)
    return text