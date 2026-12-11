"""Skill 加载：SKILL.md + frontmatter + references，按需读取（渐进披露）。"""

import os
import re
import yaml
from dataclasses import dataclass, field

SKILL_ROOT = os.path.dirname(os.path.abspath(__file__))


@dataclass
class Skill:
    name: str
    description: str
    body: str
    path: str = ""
    references: dict = field(default_factory=dict)

    def ref(self, name):
        """读一个 reference 文件（首次访问才读盘）。"""
        if name not in self.references:
            p = os.path.join(self.path, "references", name)
            if not os.path.exists(p):
                return ""
            with open(p, encoding="utf-8") as f:
                self.references[name] = f.read().strip()
        return self.references[name]

    def render(self, **variables):
        """把 {var} 占位替换成实际值。"""
        text = self.body
        for k, v in variables.items():
            text = text.replace("{" + k + "}", str(v))
        return text


def _parse_frontmatter(text):
    meta, body = {}, text
    text = text.lstrip("\ufeff")          # 容忍 BOM
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) == 3:
            meta = yaml.safe_load(parts[1]) or {}
            body = parts[2].strip()
    return meta, body


def render_template(name, variant="default", **values):
    path = os.path.join(SKILL_ROOT, "repair", "templates", name + ".md")
    with open(path, encoding="utf-8") as stream:
        _, body = _parse_frontmatter(stream.read())
    sections = re.split(r"^## (.+)$", body, flags=re.M)
    variants = {sections[i].strip(): sections[i + 1].strip() for i in range(1, len(sections), 2)}
    if variant not in variants:
        raise ValueError(f"Missing template variant: {name}/{variant}")
    return variants[variant].format_map(values)


def catalog_entries(group):
    """Read only frontmatter, without loading unused prompt bodies/references."""
    directory = os.path.join(SKILL_ROOT, group)
    if not os.path.isdir(directory):
        return []
    entries = []
    for name in sorted(os.listdir(directory)):
        path = os.path.join(directory, name, "SKILL.md")
        if not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8-sig") as stream:
            if stream.readline().strip() != "---":
                raise ValueError(f"Missing skill frontmatter: {path}")
            lines = []
            for line in stream:
                if line.strip() == "---":
                    break
                lines.append(line)
        meta = yaml.safe_load("".join(lines)) or {}
        if not meta.get("name") or not meta.get("description"):
            raise ValueError(f"Missing skill metadata: {path}")
        entries.append({"group": group, "name": meta["name"], "description": meta["description"]})
    return entries


def skill_path(group, name):
    return os.path.join(SKILL_ROOT, group, name)


def load_skill(group, name):
    """按 group/name 加载技能。group 例如 extract、verify、diagnose、repair。"""
    path = skill_path(group, name)
    md = os.path.join(path, "SKILL.md")
    if not os.path.exists(md):
        raise FileNotFoundError(f"缺少技能: {group}/{name}/SKILL.md")
    with open(md, encoding="utf-8") as f:
        meta, body = _parse_frontmatter(f.read())
    return Skill(meta.get("name", name), meta.get("description", ""), body, path)


def load_group(group):
    """加载一个分组下的全部技能，返回 {name: Skill}。"""
    root = os.path.join(SKILL_ROOT, group)
    if not os.path.isdir(root):
        return {}
    out = {}
    for name in sorted(os.listdir(root)):
        if os.path.exists(os.path.join(root, name, "SKILL.md")):
            out[name] = load_skill(group, name)
    return out


def list_references(skill):
    """列出某技能目录下可用的 reference 文件。"""
    d = os.path.join(skill.path, "references")
    if not os.path.isdir(d):
        return []
    return sorted(f for f in os.listdir(d) if f.endswith(".md"))
