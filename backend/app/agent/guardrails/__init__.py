"""Pre- and post-LLM safety guardrails.

The agent runner consults two optional gates per turn:

* **Input guardrail** — runs over the raw user query before any retriever or
  the agent's LLM sees it. If the gate trips the turn is short-circuited and
  the user receives the configured refusal text.
* **Output guardrail** — runs over the agent's final answer just before it is
  persisted and returned. If the gate trips the answer is replaced with the
  configured refusal text.

Both gates are powered by NVIDIA's `NeMo Guardrails
<https://github.com/NVIDIA/NeMo-Guardrails>`_ library. Each workspace
configures rails inline (YAML + optional Colang) per direction; see
:mod:`.nemo` for the implementation.
"""

from .nemo import (
    GuardrailDecision,
    GuardrailDirection,
    refusal_text,
    run_guardrail,
)

__all__ = [
    "GuardrailDecision",
    "GuardrailDirection",
    "refusal_text",
    "run_guardrail",
]
