"""Functional regression tests; shared setup lives in tests.support."""

from src.data.expand import dedupe, expand_count, expand_spatial, index, normalize_relation, plural, render_text, to_number


def test_to_number():
    assert to_number("five") == 5
    assert to_number("a") == 1
    assert to_number("x") == 1
    assert to_number("7") == 7
    assert to_number(12) == 12


def test_plural():
    assert plural("raccoon") == "raccoons"
    assert plural("horse") == "horses"
    assert plural("berry") == "berries"
    assert plural("box") == "boxes"


def test_normalize_relation():
    assert normalize_relation("to the left of") == "left_of"
    assert normalize_relation("under") == "below"
    assert normalize_relation("in front of") == "in_front_of"
    assert normalize_relation("on top of") == "above"


def test_expand_count_two_per_object():
    cs = expand_count([{"label": "raccoon", "count": "five"}, {"label": "horse", "count": 1}])
    assert len(cs) == 4
    assert [c["params"]["mode"] for c in cs] == ["exact", "exist", "exact", "exist"]
    assert cs[0]["params"]["n"] == 5
    assert cs[1]["text"] == "Are there any raccoons in the image?"


def test_expand_count_skips_blank():
    assert expand_count([{"label": "", "count": 1}]) == []


def test_expand_spatial_keeps_direction():
    cs = expand_spatial([{"subject": "raccoon", "relation": "under", "reference": "giraffe"}])
    assert cs[0]["params"]["relation"] == "below"
    assert cs[0]["params"]["reference"] == "giraffe"
    assert cs[0]["subject"] == "raccoon"


def test_expand_spatial_skips_incomplete():
    assert expand_spatial([{"subject": "a"}]) == []


def test_render_text_attribute():
    c = render_text({"type": "attribute", "subject": "giraffe",
                     "params": {"attr": "color", "value": "green"}})
    assert c["text"] == "Are the giraffes green?"


def test_render_text_keeps_existing():
    c = render_text({"type": "attribute", "subject": "x", "params": {}, "text": "custom"})
    assert c["text"] == "custom"


def test_dedupe():
    cs = [{"type": "count", "subject": "cat", "text": "a"},
          {"type": "count", "subject": "cat", "text": "a"},
          {"type": "count", "subject": "cat", "text": "b"}]
    assert len(dedupe(cs)) == 2


def test_index_renumbers_and_filters():
    cs = [{"type": "count", "subject": "a", "text": "t1"},
          {"type": "bogus", "subject": "b", "text": "t2"},
          {"type": "attribute", "subject": "c", "text": "t3"}]
    out = index(cs)
    assert [c.id for c in out] == ["c1", "c2"]
    assert out[1].type.value == "attribute"
