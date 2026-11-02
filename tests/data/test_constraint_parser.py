"""Functional regression tests; shared setup lives in tests.support."""

from src.data.parser import Parser
from tests.fakes import FakeParser
from tests.support import FakeChat


def test_parse_failure_retains_responses_field_and_expected_names():
    import pytest
    from src.data.entities import EntityBindingError
    chat = FakeChat(objects=[{"label": "robot", "description": "blue robot", "count": 1}],
                    attributes=[{"subject": "robots", "subject_id": "e1",
                                 "params": {"attr": "color", "value": "blue"}}])
    parser = Parser(chat)
    with pytest.raises(EntityBindingError, match="entity_label_mismatch: e1"):
        parser.parse("a blue robot")
    trace = parser.last_trace
    assert len(chat.calls) == len(trace["requests"]) == 4
    assert trace["status"] == "failed" and trace["stage"] == "binding"
    assert trace["error"] == {"code": "entity_label_mismatch", "entity_id": "e1",
                              "actual_label": "robots", "expected_label": "robot",
                              "expected_description": "blue robot", "constraint_index": 2,
                              "constraint_type": "attribute", "field": "subject"}
    assert trace["requests"][1]["response"]["constraints"][0]["subject"] == "robots"
    assert trace["unbound_constraints"][2]["subject"] == "robots"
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
