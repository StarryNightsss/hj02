"""兼容层：策略实现在 strategy/，这里保留旧导入路径。"""

from .strategy import Action, Planner, RandomPolicy, RulePolicy
from .strategy.base import Decider, rank_blocking

SKILLS = [
    {"name": "edit", "description": "对当前图做局部修改", "parameters": {}},
    {"name": "resample", "description": "用改写提示重新生成整张图", "parameters": {}},
    {"name": "accept", "description": "结束并返回当前图", "parameters": {}},
]

__all__ = ["Action", "Decider", "rank_blocking", "RulePolicy", "RandomPolicy",
           "Planner", "SKILLS"]
