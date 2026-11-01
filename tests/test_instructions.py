from src.agent import instructions as ins
from src.data.constraints import Constraint, Type


def _count(n=3, mode="exact", subj="cat"):
    return Constraint("c1", Type.COUNT, "t", subj, {"mode": mode, "n": n})


def _attr(kind="color", val="red", subj="cat"):
    return Constraint("c1", Type.ATTRIBUTE, "t", subj, {"attr": kind, "value": val})


def test_add_object_template():
    s = ins.build(_count(3), "missing_object")
    assert "Add 3 more cats" in s
    assert "Keep the existing subjects" in s


def test_remove_object_template():
    s = ins.build(_count(2), "wrong_count")
    assert "Remove only the extra cat" in s
    assert "so that 2 cats remain" in s


def test_color_template():
    s = ins.build(_attr("color", "red"))
    assert "Change the cat so that it is red" in s


def test_material_template():
    s = ins.build(_attr("material", "glass", "horse"))
    assert "glass" in s and "surface" in s


def test_pattern_template():
    s = ins.build(_attr("pattern", "striped", "raccoon"))
    assert "striped pattern" in s


def test_pose_template():
    s = ins.build(_attr("pose", "lying", "dog"))
    assert "pose so that it is clearly lying" in s


def test_relation_template():
    c = Constraint("c1", Type.SPATIAL, "t", "cat", {"relation": "left_of", "reference": "dog"})
    s = ins.build(c)
    assert "left of the dogs" in s
    assert "Do not add or remove" in s


def test_action_template():
    c = Constraint("c1", Type.ACTION, "t", "girl", {"action": "hold", "object": "rose"})
    s = ins.build(c, "wrong_action")
    assert "rose" in s and ("wrap around" in s or "hold" in s.lower())


def test_fallback_when_lacking():
    c = Constraint("c1", Type.ATTRIBUTE, "t", "", {})
    s = ins.build(c)
    assert "Fix the requirement" in s


def test_all_templates_preserve():
    for c in (_attr(), _count(), Constraint("s", Type.SPATIAL, "t", "a", {"relation": "near", "reference": "b"})):
        assert "Keep the existing subjects" in ins.build(c)

def test_all_gen_eval2_verbs_have_specific_template():
    """GenEval2 只用了 playing / chasing / jumping，三个都必须命中专用模板。"""
    from src.agent import instructions as ins
    from src.data.constraints import Constraint, Type

    expect = {
        "playing": "face each other",
        "chasing": "mid-stride behind",
        "jumping": "off the ground",
    }
    for verb, marker in expect.items():
        c = Constraint("c1", Type.ACTION, "t", "dogs", {"action": verb, "object": "cats"})
        s = ins.build(c, "wrong_action")
        assert marker in s, f"{verb} 没有命中专用模板: {s[:80]}"
        # 不能出现 chasinging 这类拼接错误
        assert "ing" + "ing" not in s


def test_verb_key_map_covers_inflections():
    from src.agent.instructions import _verb_stem
    assert _verb_stem("chasing") == "chase"
    assert _verb_stem("playing") == "play"
    assert _verb_stem("jumping") == "jump"
    assert _verb_stem("riding") == "ride"
    assert _verb_stem("unknownverb") == "unknownverb"
