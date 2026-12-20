"""The shipped config must parse to the types the validators expect."""
import pathlib

from src.core.config import load
from src.editing.local_editor import settings

CONFIG = pathlib.Path(__file__).resolve().parents[2] / "config" / "config.yaml"


def test_shipped_config_parses_validated_types():
    cfg = load(str(CONFIG))
    assert type(cfg.data.seed) is int
    assert type(cfg.data.dev_size) is int and type(cfg.data.test_size) is int
    mode = cfg.agent["local_edit"]["mode"]
    assert type(mode) is str and mode in {"off", "auto", "required"}
    settings(cfg.agent["local_edit"])
