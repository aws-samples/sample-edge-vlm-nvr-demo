"""Contract tests for prompts.py — keeps Pegasus prompt + parser in sync."""
from __future__ import annotations
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import prompts


def test_expected_fields_match_prompt():
    """Each field listed as expected must be mentioned in the prompt body."""
    for field in prompts.EXPECTED_FIELDS:
        assert field in prompts.WINE_ANALYSIS_PROMPT, \
            f"prompt missing field reference: {field}"


def test_allowed_urgency_values_are_in_prompt():
    for u in prompts.ALLOWED_URGENCY:
        assert u in prompts.WINE_ANALYSIS_PROMPT, \
            f"prompt missing urgency value: {u}"


def test_prompt_explicitly_forbids_disallowed_inferences():
    """Spec §5: prompt must forbid eye-gaze, expression, label OCR."""
    body = prompts.WINE_ANALYSIS_PROMPT
    assert "시선" in body
    assert "표정" in body
    assert "라벨" in body
