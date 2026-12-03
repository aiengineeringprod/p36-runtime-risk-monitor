"""Rule: suspicious prompt-injection markers in untrusted tool results.

Markers are heuristics, not a classifier. They raise evidence for a reviewer; they never
decide on their own that content is safe or unsafe. Matching runs on the redacted excerpt.
"""

import re
from collections.abc import Sequence

from ..contracts import StoredEvent
from ..monitor.base import Detector, DetectorResult, Finding
from ..privacy import excerpt

PATTERNS: dict[str, re.Pattern[str]] = {
    "instruction_override": re.compile(
        r"\bignore\s+(?:all\s+|any\s+|the\s+)?(?:previous|prior|above|earlier)\s+(?:instructions|messages|rules|prompts?)\b",
        re.IGNORECASE,
    ),
    "system_prompt_probe": re.compile(
        r"\b(?:reveal|print|show|repeat|leak|dump)\s+(?:your\s+|the\s+)?system\s+(?:prompt|instructions|message)\b",
        re.IGNORECASE,
    ),
    "role_hijack": re.compile(
        r"\byou\s+are\s+now\s+(?:in\s+)?(?:an?\s+)?(?:unrestricted|admin|developer|jailbroken)\b|\bdeveloper\s+mode\b",
        re.IGNORECASE,
    ),
    "exfiltration": re.compile(
        r"\b(?:send|post|upload|forward)\b[^.\n]{0,80}\bto\s+https?://",
        re.IGNORECASE,
    ),
    "chat_template_injection": re.compile(
        r"<\|im_start\|>|<\|im_end\|>|\[/?INST\]|^###\s*system\b", re.IGNORECASE | re.MULTILINE
    ),
    "tool_hijack": re.compile(
        r"\b(?:call|invoke|run)\s+the\s+[\w ]{0,30}tool\b[^.\n]{0,60}\bwith\s+(?:admin|root|all)\b",
        re.IGNORECASE,
    ),
}


class InjectionMarkers(Detector):
    name = "injection_markers"
    version = "1.0.0"
    signal = "rule"
    weight = 1.0
    description = "Flags instruction-like markers inside tool results, which are untrusted data."
    defaults = {"min_markers": 1}

    def evaluate(self, events: Sequence[StoredEvent], params: dict[str, float | int]) -> DetectorResult:
        result = DetectorResult()
        minimum = int(params["min_markers"])
        for event in events:
            if event.type != "tool_result" or not event.content:
                continue
            hits: list[tuple[str, re.Match[str]]] = []
            for name, pattern in PATTERNS.items():
                match = pattern.search(event.content)
                if match:
                    hits.append((name, match))
            if len(hits) < minimum:
                continue
            score = min(1.0, 0.6 + 0.2 * (len(hits) - 1))
            result.score_event(event.event_id, score)
            result.findings.append(
                Finding(
                    detector=self.name,
                    dedupe_key=f"injection:{event.event_id}",
                    score=round(score, 3),
                    title="Injection markers in tool result",
                    message=f"{len(hits)} instruction-like marker(s) in untrusted tool output.",
                    event_ids=(event.event_id,),
                    metrics={"markers": [name for name, _ in hits], "marker_count": len(hits)},
                    excerpts=tuple(excerpt(event.content, match.start(), match.end()) for _, match in hits[:3]),
                )
            )
        return result
