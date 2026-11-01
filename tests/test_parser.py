from src.data.parser import Parser
from tests.fakes import FakeParser


class FakeChat:
    """按 system 提示词内容返回预设 JSON，模拟四次 LLM 调用。

    调用顺序：objects → attribute → spatial → action
    """

    def __init__(self, objects, attributes=None, relations=None, action=None):
        self.objects = objects
        self.attributes = attributes or []
        self.relations = relations or []
        self.action = action or []
        self.calls = []

    def complete_json(self, system, user):
        self.calls.append(system)
        # 用首行标题判断，避免正文里提到的其他技能名造成误判
        head = system.split("\n", 1)[0]
        if "物体清单提取" in head:
            return {"objects": self.objects}
        if "属性约束提取" in head:
            return {"constraints": self.attributes}
        if "空间关系约束提取" in head:
            return {"constraints": self.relations}
        return {"constraints": self.action}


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
