"""技能注册表：暴露目录（name + description），供渐进披露的第一层使用。"""

from .loader import load_group, load_skill

GROUPS = ["extract", "verify", "diagnose", "repair", "agent"]


class SkillRegistry:
    def __init__(self):
        self._cache = {}

    def group(self, name):
        if name not in self._cache:
            self._cache[name] = load_group(name)
        return self._cache[name]

    def get(self, group, name):
        return self.group(group).get(name) or load_skill(group, name)

    def catalog(self):
        """只暴露描述，不加载完整正文——这是渐进披露的第一层。"""
        out = []
        for g in GROUPS:
            for name, skill in self.group(g).items():
                out.append({"group": g, "name": skill.name,
                            "description": skill.description})
        return out


_DEFAULT = None


def registry():
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = SkillRegistry()
    return _DEFAULT
