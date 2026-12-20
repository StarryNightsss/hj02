"""技能注册表：暴露目录（name + description），供渐进披露的第一层使用。"""

from .loader import load_group, load_skill, catalog_entries

GROUPS = ["extract", "verify", "diagnose", "repair", "agent"]


class SkillRegistry:
    def __init__(self):
        self._cache = {}
        self._skills = {}

    def group(self, name):
        if name not in self._cache:
            self._cache[name] = load_group(name)
        return self._cache[name]

    def get(self, group, name):
        key = (group, name)
        if key not in self._skills:
            self._skills[key] = load_skill(group, name)
        return self._skills[key]

    def catalog(self):
        """只暴露描述，不加载完整正文——这是渐进披露的第一层。"""
        return [entry for group in GROUPS for entry in catalog_entries(group)]


_DEFAULT = None


def registry():
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = SkillRegistry()
    return _DEFAULT
