"""Functional regression tests; shared setup lives in tests.support."""

from copy import deepcopy
import dataclasses
import json
import pytest
from src.data.constraints import freeze
from src.data.constraints import Constraint, Type
from src.data.entities import validate_conflicts
from src.data.expand import dedupe


def test_constraints_are_deeply_immutable_and_export_is_detached():
    raw = {"nested": [{"value": "red"}]}
    c = Constraint("c1", Type.ATTRIBUTE, "red", "cat", raw)
    raw["nested"][0]["value"] = "blue"
    assert c.params["nested"][0]["value"] == "red"
    with pytest.raises(dataclasses.FrozenInstanceError):
        c.subject = "dog"
    with pytest.raises(TypeError):
        c.params["nested"][0]["value"] = "blue"
    with pytest.raises(TypeError):
        c.params.update({"x": 1})
    exported = c.to_dict()
    exported["params"]["nested"][0]["value"] = "blue"
    assert c.params["nested"][0]["value"] == "red"
    assert freeze([c]).by_id("c1") is c
    assert json.loads(json.dumps(dataclasses.asdict(c)))["subject"] == "cat"


def test_semantic_dedupe_uses_parameters_not_question_text():
    a = {"type": "count", "subject": "cat", "text": "same question", "params": {"mode": "exact", "n": 2}}
    b = deepcopy(a)
    b["params"]["n"] = 3
    assert len(dedupe([a, deepcopy(a), b])) == 2
    with pytest.raises(ValueError, match="conflicting"):
        validate_conflicts([a, b])


def test_semantic_dedupe_merges_equivalent_wording():
    a = {"type": "attribute", "subject": "Cat", "params": {"attr": "color", "value": "RED"}, "text": "one"}
    b = {**a, "subject": "cat", "text": "two"}
    assert len(dedupe([a, b])) == 1


def test_attribute_conflicts_are_explicit():
    rows = [{"type": "attribute", "subject_id": "a", "params": {"attr": "color", "value": v}} for v in ("red", "blue")]
    with pytest.raises(ValueError, match="conflicting"):
        validate_conflicts(rows)
