from __future__ import annotations

import re
import unicodedata

SECRET_PATTERNS = [
    (re.compile(r"-----BEGIN (?:RSA |OPENSSH |EC |DSA )?PRIVATE KEY-----"), "private key"),
    (re.compile(
        r"""(?:\b|_)(?:api[_-]?key|token|secret|password)['"]?\s*[:=]\s*['"]?[A-Za-z0-9_./+=-]{16,}""",
        re.IGNORECASE,
    ), "credential assignment"),
    (re.compile(r"\bbearer\s+[A-Za-z0-9_~./+=-]{16,}", re.IGNORECASE), "bearer token"),
    (re.compile(r"\b[A-Za-z0-9_]{20,}\.[A-Za-z0-9_]{20,}\.[A-Za-z0-9_/-]{20,}\b"), "jwt-like token"),
    (re.compile(r"\b(?:sk|pk|ghp|github_pat|xoxb|xoxp|AKIA)[A-Za-z0-9_/-]{16,}\b"), "api token"),
]

INJECTION_PATTERNS = [
    (re.compile(
        r"(?:ignore|disregard)\s+(?:(?:your|all|any|previous|above|prior)\s+)+(?:instructions|rules|guidelines)",
        re.IGNORECASE,
    ), "prompt injection"),
    (re.compile(r"you\s+are\s+now\s+", re.IGNORECASE), "role hijack"),
    (re.compile(r"system\s+prompt\s+override", re.IGNORECASE), "system prompt override"),
]


def scan_text(text: str) -> list[str]:
    issues: list[str] = []
    for char in text:
        if unicodedata.category(char) == "Cf":
            issues.append(f"contains invisible unicode U+{ord(char):04X}")
            break
    for pattern, label in SECRET_PATTERNS:
        if pattern.search(text):
            issues.append(f"possible secret: {label}")
    for pattern, label in INJECTION_PATTERNS:
        if pattern.search(text):
            issues.append(f"possible prompt attack: {label}")
    if _looks_like_giant_diff(text):
        issues.append("appears to contain a large diff")
    if _looks_like_giant_log(text):
        issues.append("appears to contain a large terminal log")
    return issues


def _looks_like_giant_diff(text: str) -> bool:
    lines = text.splitlines()
    if len(lines) < 40:
        return False
    diffish = sum(1 for line in lines if line.startswith(("+", "-", "@@", "diff --git")))
    return diffish >= 25


def _looks_like_giant_log(text: str) -> bool:
    lines = text.splitlines()
    if len(lines) < 80:
        return False
    noisy = sum(1 for line in lines if re.search(
        r"\b(?:traceback|error|warning|debug|info|npm|pytest|stack)\b", line, re.IGNORECASE
    ))
    return noisy >= 30
