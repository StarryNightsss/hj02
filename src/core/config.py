import os

import yaml

# 项目根目录
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def root(*parts):
    return os.path.join(ROOT, *parts)


def _resolve(path):
    return path if os.path.isabs(path) else root(path)


def load_env(path="config/.env"):
    path = _resolve(path)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip())


class Cfg(dict):
    def __getattr__(self, k):
        try:
            v = self[k]
        except KeyError:
            raise AttributeError(k)
        return Cfg(v) if isinstance(v, dict) else v


def load(path="config/config.yaml"):
    load_env()
    with open(_resolve(path), encoding="utf-8") as f:
        return Cfg(yaml.safe_load(f))


def validate(cfg, method):
    if method not in {"b0", "b1", "rule", "loop"}:
        raise ValueError("Unknown experiment method")
    for label, value in (("agent.budget", cfg.agent.budget), ("baseline.n", cfg.baseline.n)):
        if type(value) is not int or value < 1:
            raise ValueError(f"{label} must be a positive integer")
    if cfg.agent.budget != cfg.baseline.n:
        raise ValueError("baseline.n must equal agent.budget for equal-budget experiments")
    if type(cfg.baseline.get("stop_on_success", False)) is not bool:
        raise ValueError("baseline.stop_on_success must be boolean")
    repair_retries = cfg.judge.get("format_repair_retries", 0)
    if type(repair_retries) is not int or not 0 <= repair_retries <= 1:
        raise ValueError("judge.format_repair_retries must be 0 or 1")
    validate_agent(cfg.agent)


def validate_agent(agent):
    from ..editing.local_editor import settings
    settings(agent.get("local_edit", {}))
    ablation = agent.get("ablation", {})
    if ablation.get("planner") or ablation.get("random_policy") or agent.get("rewrite_policy", "original") != "original":
        raise ValueError("Retired strategy requested; its implementation is archived under tmp/retired")
    if agent.get("uncertainty_override", False):
        raise ValueError("Boolean uncertainty override has been retired")
