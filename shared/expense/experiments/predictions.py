"""Predictions written before a run and committed (REQ-FLT-02)."""

from __future__ import annotations

from pathlib import Path

import yaml

from .classify import CLASSES


def load_prediction(path: Path) -> dict[str, str]:
    """Return {use case id: predicted class} from predictions/<scenario>.yaml."""
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    predicted = data.get("predictions", {})
    for uc, cls in predicted.items():
        if cls not in CLASSES:
            raise ValueError(f"{path}: {uc} has an unknown class: {cls}")
    return dict(predicted)
