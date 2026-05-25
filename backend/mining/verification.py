from __future__ import annotations

from pathlib import Path

from backend.ai.factory import AIEngineFactory
from backend.retrieval.validator import FlorenceValidator


def verify_target_in_image(path: Path, prompt: str, factory: AIEngineFactory) -> bool:
    """Backward-compatible Florence guardrail used by legacy mining code."""
    validator = FlorenceValidator(factory)
    return validator.validate_image(str(path), prompt)
