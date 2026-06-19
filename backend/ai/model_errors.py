from __future__ import annotations

MODELS_TAB_HINT = "Open the Models tab and tap Install."


class ModelNotInstalledError(RuntimeError):
    """Raised when model artifacts are missing and must be installed from the Models tab."""

    def __init__(self, model_id: str, label: str) -> None:
        self.model_id = model_id
        self.label = label
        super().__init__(f"{label} is not installed. {MODELS_TAB_HINT}")
