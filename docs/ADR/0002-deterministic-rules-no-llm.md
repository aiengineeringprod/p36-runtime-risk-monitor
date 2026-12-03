# ADR 0002: Deterministic rule and statistical detectors, with no model in the path

**Status:** Accepted

## Context
The PRD asks for an explainable monitor that is repeatable and independently testable. An LLM judge
would make scores vary between runs and would need credentials and cost controls.

## Decision
All five detectors are deterministic functions over the ordered event history. Two are rules (loops,
bursts, denial streaks, injection markers) and one is statistical (median and MAD for cost). No model
call is made, so Azure OpenAI and LangChain or LangGraph are not used in this slice.

## Consequences
- Every score can be reproduced from the events and the parameters, and every alert shows its evidence.
- Injection detection is heuristic and misses paraphrases. It is evidence for review, not a classifier.
- An LLM-based detector could be added later as a separate detector behind the same contract.
