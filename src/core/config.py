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
