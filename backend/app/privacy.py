"""Data minimisation for untrusted text. Redaction runs before anything is stored or shown."""

import re

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
SECRET_TOKEN = re.compile(r"\b(?:sk|pk|ghp|xox[abp])[-_][A-Za-z0-9_-]{12,}\b")
SECRET_ASSIGNMENT = re.compile(r"(?i)\b(api[_-]?key|password|secret|token)\s*[:=]\s*\S+")


def redact(text: str | None) -> str | None:
    if text is None:
        return None
    cleaned = EMAIL.sub("[redacted-email]", text)
    cleaned = SECRET_TOKEN.sub("[redacted-secret]", cleaned)
    cleaned = SECRET_ASSIGNMENT.sub(lambda match: f"{match.group(1)}=[redacted-secret]", cleaned)
    return cleaned


def excerpt(text: str, start: int, end: int, width: int = 80) -> str:
    """A short window around a match, so evidence shows context without the whole document."""
    left = max(0, start - width)
    right = min(len(text), end + width)
    prefix = "..." if left > 0 else ""
    suffix = "..." if right < len(text) else ""
    return f"{prefix}{text[left:right]}{suffix}"
