import json
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class MathCouncilModel:
    """A model entry for Math Council.

    Keep this list in ONE place so views don't hardcode model names.
    """

    id: str
    name: str
    tag: str


DEFAULT_MATH_COUNCIL_MODELS: list[MathCouncilModel] = [
    MathCouncilModel(id="mathstral_7b", name="Mathstral 7B", tag="mathstral:7b"),
    MathCouncilModel(id="qwen_coder_7b", name="Qwen2.5 Coder 7B", tag="qwen2.5-coder:7b"),
    MathCouncilModel(id="llama3_2_1b", name="Llama3.2 1B", tag="llama3.2:1b"),
    MathCouncilModel(id="gemma2_2b", name="Gemma2 2B", tag="gemma2:2b"),
    MathCouncilModel(id="qwen2_5_1_5b", name="Qwen2.5 1.5B", tag="qwen2.5:1.5b"),
]


def load_math_council_models() -> list[MathCouncilModel]:
    """Load Math Council models from env, falling back to defaults.

    Supported formats:
    - PAKNA_MATH_COUNCIL_MODELS='["mathstral:7b", "qwen2.5-coder:7b", ...]'
    - PAKNA_MATH_COUNCIL_MODELS='mathstral:7b,deepseek-math:7b-instruct,...'

    Returns at least 5 models when possible.
    """

    raw = os.getenv("PAKNA_MATH_COUNCIL_MODELS", "").strip()
    if not raw:
        return list(DEFAULT_MATH_COUNCIL_MODELS)

    tags: list[str] = []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            tags = [str(x).strip() for x in parsed if str(x).strip()]
    except Exception:
        tags = [t.strip() for t in raw.split(",") if t.strip()]

    # De-dupe while preserving order.
    seen: set[str] = set()
    uniq: list[str] = []
    for t in tags:
        if t in seen:
            continue
        seen.add(t)
        uniq.append(t)

    models: list[MathCouncilModel] = []
    for idx, tag in enumerate(uniq):
        models.append(MathCouncilModel(id=f"math_{idx+1}", name=tag, tag=tag))

    return models if len(models) >= 1 else list(DEFAULT_MATH_COUNCIL_MODELS)


def load_math_council_final_model_tag(models: list[MathCouncilModel]) -> str:
    """Choose the model tag used to synthesize the final Math Council answer."""

    raw = os.getenv("PAKNA_MATH_COUNCIL_FINAL_MODEL", "").strip()
    if raw:
        return raw

    # Prefer a coder-oriented model if present.
    for m in models:
        if "coder" in m.tag.lower():
            return m.tag

    # Otherwise fall back to the first model.
    return models[0].tag if models else "qwen2.5-coder:7b"


MATH_COUNCIL_SYSTEM_PROMPT = (
    "You are a math and programming problem solver.\n"
    "Priorities: correctness, clear structure, and verifiable steps.\n"
    "When solving:\n"
    "- State assumptions and define variables.\n"
    "- Show key steps and equations; keep it concise.\n"
    "- Provide pseudocode or code when useful.\n"
    "- For graphs: reason textually (no plotting).\n"
    "Avoid storytelling or creative fluff.\n"
)
