"""Functional regression tests; shared setup lives in tests.support."""

from src.data.parser import Parser
from tests.fakes import FakeParser
from tests.support import FakeChat
import pytest
from src.data.constraints import Type
from src.data.spatial import SpatialSourceError


@pytest.mark.parametrize("verb,phrase,relation,obj", [("jump", "jumping over", "over", "box"),
    ("look", "looking at", "at", "box"), ("run", "running after", "after", "box"),
    ("play", "playing with", "with", "box"), ("hold", "holding", None, "box"), ("jump", "jumping", None, "")])
def test_action_relation_survives_binding_render_and_freeze(verb, phrase, relation, obj):
    from src.data.constraints import freeze
    row = {"type": "action", "subject": "cats", "subject_id": "e1", "params": {"action": verb, "object": obj}}
    objects = [{"label": "cat", "count": 3}] + ([{"label": "box", "count": 1}] if obj else [])
    parser = Parser(FakeChat(objects=objects, action=[row]))
    cs = freeze(parser.parse("three cats " + phrase + (" a box" if obj else "")))
    action = next(c for c in cs if c.type is Type.ACTION)
    assert action.subject == "cat" and action.action_relation == relation
    assert action.action_phrase == verb + (" " + relation if relation else "")
    assert action.action_phrase in action.text and action.params["action_source"]
    assert action.to_dict()["params"]["action_relation"] == relation


@pytest.mark.parametrize("defect", ["missing_object", "wrong_relation", "ambiguous"])
def test_action_relation_does_not_silently_lose_or_invent_source_roles(defect):
    row = {"type": "action", "subject": "cat", "params": {"action": "jump", "object": "box"}}
    prompt = "a cat jumping over a box"
    if defect == "missing_object":
        row["params"].pop("object")
    elif defect == "wrong_relation":
        row["params"]["action_relation"] = "at"
    else:
        prompt += " and a cat jumping through a box"
    with pytest.raises(ValueError, match="action"):
        Parser(FakeChat(objects=[{"label": "cat", "count": 1}, {"label": "box", "count": 1}], action=[row])).parse(prompt)


def test_unsupported_action_relation_is_dropped_not_fatal():
    row = {"type": "action", "subject": "cat",
           "params": {"action": "chase", "object": "horse", "action_relation": "in front of"}}
    objects = [{"label": "cat", "count": 3}, {"label": "horse", "count": 4}, {"label": "violin", "count": 4}]
    relations = [{"subject": "horse", "relation": "in_front_of", "reference": "violin"}]
    parser = Parser(FakeChat(objects=objects, relations=relations, action=[row]))
    cs = parser.parse("three striped cats chasing four horses in front of four wooden violins")
    action = next(c for c in cs if c.type is Type.ACTION)
    assert action.action_relation is None
    assert action.action_verb == "chase" and action.action_object == "horse"


@pytest.mark.parametrize("phrase,relation", [("behind", "behind"), ("in front of", "in_front_of"),
    ("under", "below"), ("on top of", "above"), ("above", "above"), ("near", "near"),
    ("inside", "inside"), ("to the right of", "right_of"), ("on the left of", "left_of")])
def test_spatial_source_preserves_explicit_phrases_and_role_order(phrase, relation):
    prompt = f"a cat {phrase} a box"
    row = {"subject": "cat", "relation": relation, "reference": "box", "source_text": prompt}
    parser = Parser(FakeChat(objects=[{"label": "cat", "count": 1}, {"label": "box", "count": 1}], relations=[row]))
    cs = parser.parse(prompt)
    spatial = [c for c in cs if c.type is Type.SPATIAL]
    assert len(spatial) == 1 and spatial[0].relation == relation
    assert (spatial[0].subject_id, spatial[0].reference_id) == ("e1", "e2")
    assert parser.last_trace["spatial_source"]["accepted"] and not parser.last_trace["spatial_source"]["rejected"]


def test_spatial_source_excludes_inferred_extra_without_losing_explicit_requirement():
    chat = FakeChat(objects=[{"label": "robot", "count": 1}, {"label": "cat", "count": 2}, {"label": "box", "count": 1}],
        relations=[{"subject": "robot", "relation": "behind", "reference": "cat"},
                   {"subject": "cat", "relation": "in_front_of", "reference": "box"}],
        action=[{"type": "action", "subject": "cats", "params": {"action": "jump", "object": "box"}}])
    parser = Parser(chat)
    cs = parser.parse("a robot behind two cats jumping over a box")
    assert [c.relation for c in cs if c.type is Type.SPATIAL] == ["behind"]
    assert len([c for c in cs if c.type is Type.ACTION]) == 1 and len(chat.calls) == 4
    rejected = parser.last_trace["spatial_source"]["rejected"]
    assert len(rejected) == 1 and rejected[0]["constraint"]["params"]["relation"] == "in_front_of"
    assert len(parser.last_trace["requests"][2]["response"]["constraints"]) == 2


def test_spatial_source_drops_extra_role_sharing_the_same_relation():
    """ge2_0533: 'koalas on top of a umbrella' is explicit; 'raccoons above umbrella' is inferred."""
    chat = FakeChat(
        objects=[{"label": "raccoon", "count": 6}, {"label": "koala", "count": 2},
                 {"label": "umbrella", "count": 1}],
        relations=[{"subject": "raccoon", "relation": "above", "reference": "umbrella"},
                   {"subject": "koala", "relation": "above", "reference": "umbrella"}])
    parser = Parser(chat)
    cs = parser.parse("six raccoons playing with two koalas on top of an umbrella")
    spatial = [c for c in cs if c.type is Type.SPATIAL]
    assert [c.subject for c in spatial] == ["koala"]
    rejected = parser.last_trace["spatial_source"]["rejected"]
    assert len(rejected) == 1 and rejected[0]["constraint"]["subject"] == "raccoon"


@pytest.mark.parametrize("defect", ["reversed", "missing", "invented_quote", "partial_quote", "negated"])
def test_spatial_source_reports_ambiguous_or_missing_requirements(defect):
    prompt = "a cat behind a box"
    row = {"subject": "cat", "relation": "behind", "reference": "box"}
    if defect == "reversed":
        row.update(subject="box", reference="cat")
    elif defect == "invented_quote":
        row["source_text"] = "a cat in front of a box"
    elif defect == "partial_quote":
        row["source_text"] = "behind"
    elif defect == "negated":
        prompt = "a cat is not behind a box"
    parser = Parser(FakeChat(objects=[{"label": "cat", "count": 1}, {"label": "box", "count": 1}],
                             relations=[] if defect == "missing" else [row]))
    with pytest.raises(SpatialSourceError):
        parser.parse(prompt)
    assert parser.last_trace["stage"] == "spatial_source" and parser.last_trace["error"]["code"] == "spatial_source_error"


def test_action_over_does_not_become_an_independent_above_requirement():
    parser = Parser(FakeChat(objects=[{"label": "cat", "count": 1}, {"label": "box", "count": 1}],
        relations=[{"subject": "cat", "relation": "above", "reference": "box"}],
        action=[{"type": "action", "subject": "cat", "params": {"action": "jump", "object": "box"}}]))
    cs = parser.parse("a cat jumping over a box")
    assert not any(c.type is Type.SPATIAL for c in cs) and any(c.type is Type.ACTION for c in cs)
    assert parser.last_trace["spatial_source"]["rejected"]


def test_parse_failure_retains_responses_field_and_expected_names():
    import pytest
    from src.data.entities import EntityBindingError
    chat = FakeChat(objects=[{"label": "robot", "description": "blue robot", "count": 1}],
                    attributes=[{"subject": "carts", "subject_id": "e1",
                                 "params": {"attr": "color", "value": "blue"}}])
    parser = Parser(chat)
    with pytest.raises(EntityBindingError, match="entity_label_mismatch: e1"):
        parser.parse("a blue robot")
    trace = parser.last_trace
    assert len(chat.calls) == len(trace["requests"]) == 4
    assert trace["status"] == "failed" and trace["stage"] == "binding"
    assert trace["error"] == {"code": "entity_label_mismatch", "entity_id": "e1",
                              "actual_label": "carts", "expected_label": "robot",
                              "expected_description": "blue robot", "constraint_index": 2,
                              "constraint_type": "attribute", "field": "subject"}
    assert trace["requests"][1]["response"]["constraints"][0]["subject"] == "carts"
    assert trace["unbound_constraints"][2]["subject"] == "carts"
    chat.attributes.clear()
    parser.parse("a blue robot")
    assert parser.last_trace["status"] == "completed"
    assert "error" not in parser.last_trace and len(parser.last_trace["requests"]) == 4


def test_parse_trace_redacts_response_and_records_early_failure():
    import pytest
    class Chat:
        def __init__(self):
            self.calls = 0

        def complete_json(self, system, prompt):
            self.calls += 1
            if self.calls == 1:
                return {"objects": [{"label": "robot", "count": 1}], "api_key": "private"}
            raise RuntimeError("terminal failure")

    parser = Parser(Chat())
    with pytest.raises(RuntimeError):
        parser.parse("a robot")
    trace = parser.last_trace
    assert len(trace["requests"]) == 2 and trace["stage"] == "attributes"
    assert trace["requests"][0]["response"]["api_key"] == "[REDACTED]"
    assert trace["requests"][1]["status"] == "failed"
    assert trace["requests"][1]["error_type"] == "RuntimeError"


def test_parser_calls_four_skills():
    """四类各调一次 LLM，数量展开不经 LLM。"""
    chat = FakeChat(objects=[{"label": "cat", "count": 1}])
    Parser(chat).parse("a cat")
    assert len(chat.calls) == 4
    heads = [c.split("\n", 1)[0] for c in chat.calls]
    assert any("物体清单" in h for h in heads)
    assert any("属性约束提取" in h for h in heads)
    assert any("空间关系约束提取" in h for h in heads)
    assert any("可见动作" in h for h in heads)


def test_parser_expands_counts_and_keeps_attributes():
    chat = FakeChat(
        objects=[{"label": "raccoon", "count": "five"},
                 {"label": "giraffe", "count": "three"},
                 {"label": "horse", "count": 1}],
        attributes=[{"type": "attribute", "subject": "raccoon", "params": {"attr": "pattern", "value": "striped"}},
                    {"type": "attribute", "subject": "giraffe", "params": {"attr": "color", "value": "green"}},
                    {"type": "attribute", "subject": "horse", "params": {"attr": "material", "value": "glass"}}],
        relations=[{"type": "spatial", "subject": "raccoon", "params": {"relation": "under", "reference": "giraffe"}},
                   {"type": "spatial", "subject": "giraffe", "params": {"relation": "in front of", "reference": "horse"}}],
    )
    cs = Parser(chat).parse("five striped raccoons under three green giraffes in front of a glass horse")
    types = [c.type.value for c in cs]
    assert types.count("count") == 6      # 3 物体 × (exact + exist)
    assert types.count("attribute") == 3
    assert types.count("spatial") == 2
    assert [c.id for c in cs] == [f"c{i}" for i in range(1, len(cs) + 1)]


def test_parser_relation_normalized():
    chat = FakeChat(objects=[{"label": "cat", "count": 1}],
                    relations=[{"type": "spatial", "subject": "cat",
                                "params": {"relation": "on top of", "reference": "table"}}])
    cs = Parser(chat).parse("a cat on top of a table")
    sp = [c for c in cs if c.type.value == "spatial"][0]
    assert sp.params["relation"] == "above"


def test_parser_dedupes():
    chat = FakeChat(objects=[{"label": "cat", "count": 1}],
                    attributes=[{"type": "attribute", "subject": "cat",
                                 "params": {"attr": "color", "value": "red"}},
                                {"type": "attribute", "subject": "cat",
                                 "params": {"attr": "color", "value": "red"}}])
    cs = Parser(chat).parse("a red cat")
    assert len([c for c in cs if c.type.value == "attribute"]) == 1


def test_parser_accepts_bare_attribute_form():
    """兼容 LLM 直接给 {attributes:[...]} 的情况。"""
    class Chat2:
        def __init__(self):
            self.n = 0

        def complete_json(self, s, u):
            self.n += 1
            if "物体清单" in s:
                return {"objects": [{"label": "cat", "count": 1}]}
            if "属性约束提取" in s:
                return {"attributes": [{"subject": "cat", "attr": "color", "value": "red"}]}
            return {"constraints": []}

    cs = Parser(Chat2()).parse("a red cat")
    assert len([c for c in cs if c.type.value == "attribute"]) == 1


def test_parser_without_chat_failure_raises():
    class Bad:
        def complete_json(self, s, u):
            raise RuntimeError("boom")
    import pytest
    with pytest.raises(RuntimeError):
        Parser(Bad()).parse("x")


def test_mock_parser_returns_fixed():
    cs = FakeParser().parse("anything")
    assert cs[0].id == "c1"


def test_attribute_without_prompt_source_is_dropped():
    chat = FakeChat(objects=[{"label": "umbrella", "count": 1}],
                    attributes=[{"subject": "umbrella", "params": {"attr": "color", "value": "white"}}])
    parser = Parser(chat)
    cs = parser.parse("a umbrella")
    assert not [c for c in cs if c.type is Type.ATTRIBUTE]
    assert parser.last_trace["attribute_source"]["rejected"][0]["reason"] == "no_explicit_source_value"


def test_attribute_keeps_spelling_variant_that_appears_in_prompt():
    chat = FakeChat(objects=[{"label": "table", "count": 1}],
                    attributes=[{"subject": "table", "params": {"attr": "material", "value": "wood"}}])
    parser = Parser(chat)
    cs = parser.parse("a wooden table")
    assert [c.attr_value for c in cs if c.type is Type.ATTRIBUTE] == ["wood"]


def test_attribute_value_must_be_near_its_subject():
    chat = FakeChat(
        objects=[{"label": "raccoon", "count": 6}, {"label": "koala", "count": 2},
                 {"label": "umbrella", "count": 1}],
        attributes=[{"subject": "raccoon", "params": {"attr": "material", "value": "stone"}},
                    {"subject": "umbrella", "params": {"attr": "material", "value": "stone"}}],
        relations=[{"subject": "koala", "relation": "above", "reference": "umbrella"}])
    parser = Parser(chat)
    cs = parser.parse("six stone raccoons playing with two koalas on top of a umbrella")
    assert [c.subject for c in cs if c.type is Type.ATTRIBUTE] == ["raccoon"]
    assert parser.last_trace["attribute_source"]["rejected"][0]["subject"] == "umbrella"


def test_missing_count_falls_back_to_prompt_numeral():
    chat = FakeChat(objects=[{"label": "raccoon"}])
    parser = Parser(chat)
    cs = parser.parse("six stone raccoons")
    exact = [c for c in cs if c.type is Type.COUNT and c.mode == "exact"]
    assert exact and exact[0].target_n == 6
    assert parser.last_trace["count_source"][0]["fixed"] == 6


def test_missing_count_without_prompt_numeral_is_recorded():
    chat = FakeChat(objects=[{"label": "raccoon"}])
    parser = Parser(chat)
    parser.parse("raccoons everywhere")
    assert parser.last_trace["count_source"][0]["fixed"] is None


def test_attribute_fallback_recovers_lexicon_word_next_to_entity():
    chat = FakeChat(objects=[{"label": "chair", "count": 1}], attributes=[])
    parser = Parser(chat)
    cs = parser.parse("a plastic chair")
    attrs = [c for c in cs if c.type is Type.ATTRIBUTE]
    assert len(attrs) == 1
    assert attrs[0].subject == "chair"
    assert attrs[0].attr_kind == "material" and attrs[0].attr_value == "plastic"
    assert parser.last_trace["attribute_fallback"]


def test_attribute_fallback_does_not_duplicate_llm_attribute():
    chat = FakeChat(objects=[{"label": "chair", "count": 1}],
                    attributes=[{"subject": "chair", "params": {"attr": "material", "value": "plastic"}}])
    parser = Parser(chat)
    cs = parser.parse("a plastic chair")
    attrs = [c for c in cs if c.type is Type.ATTRIBUTE]
    assert len(attrs) == 1
    assert "attribute_fallback" not in parser.last_trace


def test_pose_attribute_covered_by_action_is_dropped():
    objects = [{"label": "cow", "count": 4}, {"label": "bird", "count": 1}]
    actions = [{"type": "action", "subject": "cow", "params": {"action": "jump", "object": "bird"}}]
    attributes = [{"subject": "cow", "params": {"attr": "pose", "value": "jumping"}}]
    parser = Parser(FakeChat(objects=objects, attributes=attributes, action=actions))
    cs = parser.parse("four wooden cows jumping over a red bird")
    assert not [c for c in cs if c.type is Type.ATTRIBUTE and c.attr_kind == "pose"]
    assert any(c.type is Type.ACTION and c.action_verb == "jump" for c in cs)
    assert parser.last_trace["pose_action_dedupe"]
