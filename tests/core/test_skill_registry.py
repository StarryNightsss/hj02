"""Functional regression tests; shared setup lives in tests.support."""

from src.skills.loader import list_references, load_group, load_skill
from src.skills.registry import SkillRegistry


GROUPS = ("extract", "verify", "diagnose", "repair")


def test_all_groups_load():
    for g in GROUPS:
        skills = load_group(g)
        assert skills, g


def test_extract_skills():
    skills = load_group("extract")
    assert set(skills) == {"objects", "attribute", "spatial", "action"}
    for name, s in skills.items():
        assert s.name == name
        assert s.description
        assert len(s.body) > 100


def test_judge_skill_and_references():
    s = load_skill("verify", "judge")
    assert "三态" in s.body
    refs = list_references(s)
    assert set(refs) >= {"count.md", "attribute.md", "spatial.md", "action.md"}
    assert "striped" in s.ref("attribute.md")


def test_diagnose_skill():
    s = load_skill("diagnose", "rootcause")
    assert "localizable" in s.body
    assert "localizable" in s.ref("localizability.md")


def test_repair_policy_and_templates():
    p = load_skill("repair", "policy")
    assert "edit" in p.body and "resample" in p.body
    from src.skills import loader
    import os
    tdir = os.path.join(loader.SKILL_ROOT, "repair", "templates")
    files = sorted(f for f in os.listdir(tdir) if f.endswith(".md"))
    assert files == ["add-object.md", "change-action.md", "change-attribute.md",
                     "change-relation.md", "remove-object.md"]


def test_render_substitutes():
    s = load_skill("extract", "objects")
    out = s.render(prompt="a red cat")
    assert isinstance(out, str) and out


def test_registry_catalog_lazy():
    reg = SkillRegistry()
    cat = reg.catalog()
    # 4 extract + judge + auditor + rootcause + policy + rewriter
    # + action-hints + material-hints + director + tool-guide + reject-guide
    assert len(cat) == 15  # Includes the optional independent quality reviewer.
    assert all("description" in c and "name" in c for c in cat)


def test_missing_skill_raises():
    import pytest
    with pytest.raises(FileNotFoundError):
        load_skill("extract", "nope")


def test_no_hardcoded_prompts_in_src():
    """所有 prompt 必须在 SKILL.md 里；源码里不许再有提示词常量。"""
    import pathlib
    import re
    bad = []
    for p in pathlib.Path("src").rglob("*.py"):
        if "__pycache__" in str(p):
            continue
        text = p.read_text(encoding="utf-8")
        if re.search(r"^(SYS|PLANNER_SYS|OBJECTS_SYS|STRUCT_SYS)\s*=", text, re.M):
            bad.append(str(p))
    assert not bad, f"仍有硬编码 prompt: {bad}"


def test_prompts_come_from_skills():
    """验证 judge / diagnose / parser 拿到的提示词确实来自 SKILL.md。"""
    from src.agent.diagnosis import build_prompt as diag_prompt
    from src.verifier.judge import build_prompt as judge_prompt
    from src.data.constraints import Constraint, Type

    jp = judge_prompt([Constraint("c1", Type.COUNT, "t", "cat", {"mode": "exist", "n": 1})])
    assert "三态" in jp and "数量判定细则" in jp

    dp = diag_prompt()
    assert "localizable" in dp and "失败类型分类表" in dp


def test_agent_skills():
    from src.skills.loader import load_group
    skills = load_group("agent")
    assert set(skills) == {"director", "tool-guide", "reject-guide"}
    assert "冻结" in skills["director"].body
    assert "give_up" in skills["tool-guide"].body
    assert "edit_repeat" in skills["reject-guide"].body
