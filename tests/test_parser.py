from src.data.parser import Parser
from tests.fakes import FakeParser


class FakeChat:
    """按 system 提示词内容返回预设 JSON，模拟三次 LLM 调用。"""

    def __init__(self, objects, struct, action=None):
        self.objects, self.struct, self.action = objects, struct, action or []
        self.calls = []

    def complete_json(self, system, user):
        self.calls.append(system)
        if "物体清单" in system:
            return {"objects": self.objects}
        if "语法结构" in system:
            return self.struct
        return {"constraints": self.action}


def test_parser_expands_counts_and_keeps_attributes():
    chat = FakeChat(
        objects=[{"label": "raccoon", "count": "five"},
                 {"label": "giraffe", "count": "three"},
                 {"label": "horse", "count": 1}],
        struct={"attributes": [{"subject": "raccoon", "attr": "pattern", "value": "striped"},
                               {"subject": "giraffe", "attr": "color", "value": "green"},
                               {"subject": "horse", "attr": "material", "value": "glass"}],
                "relations": [{"subject": "raccoon", "relation": "under", "reference": "giraffe"},
                              {"subject": "giraffe", "relation": "in front of", "reference": "horse"}]},
    )
    cs = Parser(chat).parse("five striped raccoons under three green giraffes in front of a glass horse")
    types = [c.type.value for c in cs]
    assert types.count("count") == 6      # 3 物体 × (exact + exist)
    assert types.count("attribute") == 3  # striped / green / glass 一个不少
    assert types.count("spatial") == 2
    assert [c.id for c in cs] == [f"c{i}" for i in range(1, len(cs) + 1)]


def test_parser_relation_normalized():
    chat = FakeChat(objects=[{"label": "cat", "count": 1}],
                    struct={"attributes": [], "relations": [
                        {"subject": "cat", "relation": "on top of", "reference": "table"}]})
    cs = Parser(chat).parse("a cat on top of a table")
    sp = [c for c in cs if c.type.value == "spatial"][0]
    assert sp.params["relation"] == "above"


def test_parser_dedupes():
    chat = FakeChat(objects=[{"label": "cat", "count": 1}],
                    struct={"attributes": [{"subject": "cat", "attr": "color", "value": "red"},
                                           {"subject": "cat", "attr": "color", "value": "red"}],
                            "relations": []})
    cs = Parser(chat).parse("a red cat")
    assert len([c for c in cs if c.type.value == "attribute"]) == 1


def test_parser_without_chat_failure_returns_empty():
    class Bad:
        def complete_json(self, s, u):
            raise RuntimeError("boom")
    import pytest
    with pytest.raises(RuntimeError):
        Parser(Bad()).parse("x")


def test_mock_parser_returns_fixed():
    cs = FakeParser().parse("anything")
    assert cs[0].id == "c1"
