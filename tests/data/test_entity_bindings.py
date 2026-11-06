"""Functional regression tests; shared setup lives in tests.support."""

from copy import deepcopy
from pathlib import Path
import json
import pytest
from src.agent.instructions import grounded_edit
from src.data.constraints import Constraint, Type
from src.data.entities import EntityTable, validate_bindings
from src.data.parser import Parser
from tests.support import FakeChat, entity_table


@pytest.mark.parametrize("canonical,variant", [("elephant", "elephants"), ("elephants", "elephant"),
    ("red cat", "red cats"), ("mouse", "mice"), ("mice", "mouse"), ("person", "people"),
    ("blue butterfly", "blue butterflies"), ("box", "boxes"), ("glass", "glasses"), ("toy", "toys"),
    ("sheep", "sheep")])
def test_unique_number_variants_resolve_to_table_canonical_name(canonical, variant):
    table = EntityTable([{"label": canonical, "count": 3}])
    assert table.resolve(variant, "e1")["description"] == canonical
    assert table.resolve(variant)["entity_id"] == "e1" and len(table.rows) == 1
    rows = [{"type": "action", "subject": variant, "subject_id": "e1", "params": {"action": "jump"}}]
    table.bind(rows)
    assert rows[0]["subject"] == canonical
    if canonical != variant:
        assert table.normalizations[0]["before"] == variant
        assert table.normalizations[0]["after"] == canonical


@pytest.mark.parametrize("canonical,wrong", [("glass", "glas"), ("news", "new"), ("sheep", "sheeps"),
    ("mouse", "mouses"), ("red cat", "blue cats"), ("red cat", "red robotic cats"), ("elephant", "monkeys")])
def test_number_normalization_never_guesses_unknown_or_conflicting_names(canonical, wrong):
    table = EntityTable([{"label": canonical}])
    with pytest.raises(ValueError, match="mismatch"):
        table.resolve(wrong, "e1")


@pytest.mark.parametrize("explicit", ["", "red", "blue"])
def test_plural_bare_name_cannot_collapse_distinct_groups(explicit):
    table = EntityTable([{"entity_id": "red", "label": "cat", "description": "red cat"},
                         {"entity_id": "blue", "label": "cat", "description": "blue cat"}])
    with pytest.raises(ValueError, match="ambiguous"):
        table.resolve("cats", explicit)
    assert table.resolve("red cats", "red")["description"] == "red cat"
    with pytest.raises(ValueError, match="mismatch"):
        table.resolve("red cats", "blue")


def test_parser_number_variant_keeps_original_trace_and_canonicalizes_roles():
    chat = FakeChat(objects=[{"label": "elephant", "count": 3}, {"label": "monkey", "count": 1}],
                    action=[{"type": "action", "subject": "elephants", "subject_id": "e1",
                             "object_id": "e2", "params": {"action": "jump", "object": "monkeys"}}])
    parser = Parser(chat)
    cs = parser.parse("three elephants jumping over a monkey")
    action = next(c for c in cs if c.type is Type.ACTION)
    assert (action.subject, action.action_object, action.subject_id, action.object_id) == ("elephant", "monkey", "e1", "e2")
    assert len(chat.calls) == 4 and len(parser.last_entities) == 2
    assert parser.last_trace["unbound_constraints"][-1]["subject"] == "elephants"
    changes = parser.last_trace["binding_normalizations"]
    assert {x["field"] for x in changes} == {"subject", "params.object"}


def test_declared_unique_aliases_bind_without_extra_entities_or_fuzzy_matching():
    table = EntityTable([{"label": "robot", "description": "red robot", "aliases": ["red robots"]}])
    assert table.resolve("  RED robots ", "e1")["description"] == "red robot"
    assert table.resolve("red robots")["entity_id"] == "e1" and len(table.rows) == 1
    with pytest.raises(ValueError, match="mismatch"):
        table.resolve("blue robot", "e1")
    with pytest.raises(ValueError, match="mismatch"):
        table.resolve("red robotic agent", "e1")


def test_ambiguous_or_conflicting_alias_cannot_override_groups_with_an_id():
    table = EntityTable([{"label": "robot", "description": "red robot", "aliases": ["robots"]},
                         {"label": "robot", "description": "blue robot", "aliases": ["robots"]}])
    for explicit in ("", "e1", "e2"):
        with pytest.raises(ValueError, match="ambiguous"):
            table.resolve("robots", explicit)
    assert table.resolve("red robot", "e1")["entity_id"] == "e1"
    with pytest.raises(ValueError, match="mismatch"):
        table.resolve("blue robot", "e1")


@pytest.mark.parametrize("aliases", ["robots", [""], ["e9"]])
def test_alias_declaration_must_be_nonempty_names(aliases):
    with pytest.raises(ValueError, match="invalid_entity_aliases"):
        EntityTable([{"label": "robot", "aliases": aliases}])


def test_declared_alias_cannot_shadow_a_custom_entity_id():
    with pytest.raises(ValueError, match="invalid_entity_aliases"):
        EntityTable([{"entity_id": "first", "label": "robot"}, {"label": "cart", "aliases": ["first"]}])


def test_same_class_distinct_groups_keep_attributes_and_relation_roles():
    chat = FakeChat(objects=[{"entity_id": "red", "label": "cat", "description": "red cat", "count": 1},
                             {"entity_id": "blue", "label": "cat", "description": "blue cat", "count": 1}],
                    attributes=[{"type": "attribute", "subject": "cat", "subject_id": "red", "params": {"attr": "color", "value": "red"}},
                                {"type": "attribute", "subject": "cat", "subject_id": "blue", "params": {"attr": "color", "value": "blue"}}],
                    relations=[{"subject": "cat", "subject_id": "red", "reference": "cat", "reference_id": "blue", "relation": "left of"}])
    parser = Parser(chat)
    cs = parser.parse("a red cat left of a blue cat")
    attrs = [c for c in cs if c.type is Type.ATTRIBUTE]
    assert {(c.subject_id, c.subject, c.attr_value) for c in attrs} == {
        ("red", "red cat", "red"), ("blue", "blue cat", "blue")}
    relation = next(c for c in cs if c.type is Type.SPATIAL)
    assert (relation.subject_id, relation.reference_id, relation.relation) == ("red", "blue", "left_of")
    assert "red cat" in relation.text and "blue cat" in relation.text
    assert len(chat.calls) == 4 and len(parser.last_entities) == 2


def test_ambiguous_same_label_never_silently_binds_first_group():
    table = EntityTable([{"label": "cat", "entity_id": "a"}, {"label": "cat", "entity_id": "b"}])
    with pytest.raises(ValueError, match="ambiguous"):
        table.bind([{"type": "attribute", "subject": "cat", "params": {"attr": "color", "value": "red"}}])


@pytest.mark.parametrize("subject,obj,form", [
    ("person", "robot", "names"),
    ("person", "robot", "aliases"),
    ("person", "robot", "id_only"),
    ("person", "robot", "mixed"),
    ("bird", "horse", "aliases"),
    ("robot", "cart", "aliases"),
    ("circle", "square", "aliases"),
])
def test_parser_normalizes_output_variants_without_extra_calls(subject, obj, form):
    action = {"type": "action", "params": {"action": "chase"}}
    if form == "names":
        action.update(subject=subject)
        action["params"]["object"] = obj
    elif form == "aliases":
        action.update(subject="e1")
        action["params"]["object"] = "e2"
    elif form == "id_only":
        action.update(subject_id="e1", object_id="e2")
    else:
        action.update(subject="e1", subject_id="e1")
        action["params"].update(object=obj, object_id="e2")
    chat = FakeChat([{"label": subject, "count": 1}, {"label": obj, "count": 1}], action=[action])
    parser = Parser(chat)
    constraints = parser.parse("generic source task")
    target = next(c for c in constraints if c.type is Type.ACTION)
    assert (target.subject, target.action_object, target.subject_id, target.object_id) == (subject, obj, "e1", "e2")
    assert len(parser.last_entities) == 2 and len(chat.calls) == 4
    assert "object_id" not in target.params
    command = grounded_edit(target, constraints)
    assert '"subject": "e1"' not in command and '"object": "e2"' not in command
    assert subject in command and obj in command


@pytest.mark.parametrize("label,explicit", [("e1", "e2"), ("person", "e2"),
                                           ("e99", ""), ("", "e99")])
def test_conflicting_or_unknown_id_cannot_create_pseudo_entity(label, explicit):
    entities = entity_table()
    with pytest.raises(ValueError):
        entities.resolve(label, explicit)
    assert len(entities.rows) == 2


def test_omitted_natural_entity_stays_explicit_referent():
    entities = entity_table()
    row = entities.resolve("box")
    assert row["kind"] == "referent" and row["count"] is None
    assert entities.resolve("box") is row


def test_same_class_groups_use_id_to_preserve_roles():
    entities = EntityTable([{"entity_id": "red", "label": "cat", "description": "red cat"},
                            {"entity_id": "blue", "label": "cat", "description": "blue cat"}])
    row = {"type": "action", "subject": "blue", "params": {"action": "follow", "object": "red"}}
    entities.bind([row])
    validate_bindings([row])
    assert row["subject"] == "blue cat" and row["subject_id"] == "blue"
    assert row["params"]["object"] == "red cat" and row["object_id"] == "red"
    with pytest.raises(ValueError, match="ambiguous"):
        entities.resolve("cat")


def test_parser_id_only_attributes_and_spatial_are_not_dropped():
    chat = FakeChat([{"label": "person", "count": 1}, {"label": "robot", "count": 1}],
                    attributes=[{"type": "attribute", "subject_id": "e1", "params": {"attr": "color", "value": "red"}}],
                    relations=[{"subject_id": "e1", "reference_id": "e2", "relation": "left of"}])
    cs = Parser(chat).parse("a red person left of a robot")
    attr = next(c for c in cs if c.type is Type.ATTRIBUTE)
    spatial = next(c for c in cs if c.type is Type.SPATIAL)
    assert attr.subject == spatial.subject == "person"
    assert spatial.reference == "robot" and spatial.reference_id == "e2"
    assert "person" in spatial.text and "robot" in spatial.text


@pytest.mark.parametrize("kind", ["attribute", "spatial", "action"])
def test_parser_rejects_top_nested_id_conflicts(kind):
    row = {"type": kind, "subject": "person", "subject_id": "e1",
           "params": {"subject_id": "e2", "attr": "color", "value": "red",
                      "action": "chase", "object": "robot", "relation": "left of", "reference": "robot"}}
    kwargs = {"attributes" if kind == "attribute" else "relations" if kind == "spatial" else "action": [row]}
    chat = FakeChat([{"label": "person", "count": 1}, {"label": "robot", "count": 1}], **kwargs)
    with pytest.raises(ValueError, match="conflict"):
        Parser(chat).parse("task")


def test_inconsistent_readable_names_for_same_id_are_rejected():
    rows = [Constraint("a", Type.COUNT, "count", "person", {"n": 1}, "e1"),
            Constraint("b", Type.ATTRIBUTE, "red", "robot", {"value": "red"}, "e1")]
    with pytest.raises(ValueError, match="inconsistent"):
        validate_bindings(rows)


def test_actual_previous_run_shape_is_normalized_without_rejudgment():
    path = Path("outputs/runs/20261102-125558_phase2c_ge2_0616/trajectories/ge2_0616.json")
    if not path.is_file():
        pytest.skip("Optional local trajectory unavailable; generic ID-variant regressions remain required")
    t = json.loads(path.read_text(encoding="utf-8"))
    action = deepcopy(next(c for c in t["constraints"] if c["type"] == "action"))
    # Reconstruct the observed ID-in-name output BEFORE the old faulty binder.
    action.pop("subject_id"); action.pop("object_id")
    objects = [{**r, "label": r["label"]} for r in t["entities"] if r["kind"] == "group"]
    entities = EntityTable(objects)
    entities.bind([action])
    validate_bindings([action])
    assert action["subject_id"] == "e1" and action["object_id"] == "e2"
    assert len(entities.rows) == len(objects)
    assert not action["subject"].startswith("e1") and not action["params"]["object"].startswith("e2")


def test_alias_normalization_does_not_swap_action_roles():
    row = {"type": "action", "subject": "e2", "params": {"action": "follow", "object": "e1"}}
    entity_table().bind([row])
    assert row["subject"] == "robot" and row["subject_id"] == "e2"
    assert row["params"]["object"] == "person" and row["object_id"] == "e1"
