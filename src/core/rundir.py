"""运行目录：每次实验一个带时间戳的独立目录，永不覆盖。

    outputs/runs/20260115-164512_main_loop/
        meta.json          这次跑的完整配置与 git 状态
        trajectories/      每条 prompt 一个轨迹
        images/            全部轮次与全部候选的图，按 _r{轮}_c{候选} 命名
"""

import json
import os
import subprocess
import time


def _git(*args):
    try:
        return subprocess.run(["git", *args], capture_output=True, text=True,
                              timeout=5).stdout.strip()
    except Exception:
        return ""


def make_run_dir(base, experiment):
    """建目录并返回它的绝对路径。绝不覆盖已有目录——同秒重名就加序号。"""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    path = os.path.join(base, f"{stamp}_{experiment}")
    n = 2
    while os.path.exists(path):
        path = os.path.join(base, f"{stamp}_{experiment}_{n}")
        n += 1
    os.makedirs(os.path.join(path, "trajectories"))
    os.makedirs(os.path.join(path, "images"))
    return path


def write_meta(run_dir, cfg, experiment, extra=None, data_path=None, prompt_ids=None):
    from .provenance import collect_provenance, redact, digest_json, digest_file
    meta = {
        "run": os.path.basename(run_dir),
        "experiment": experiment,
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "generator": cfg.generator.get("provider"),
        "generator_model": (cfg.generator.get("qwen_model", "qwen-image-2.1-pro")
                            if cfg.generator.get("provider") == "qwenimage" else cfg.generator.get("model")),
        "judge": cfg.judge.get("model"),
        "mode": cfg.agent.get("mode"),
        "budget": cfg.agent.get("budget"),
        "max_rounds": cfg.agent.get("max_rounds"),
        "rewrites": cfg.agent.get("rewrites"),
        "max_repair": cfg.agent.get("max_repair"),
        "ablation": dict(cfg.agent.get("ablation") or {}),
        "git_commit": _git("rev-parse", "--short", "HEAD"),
        "git_dirty": bool(_git("status", "--porcelain")),
        "effective_config": (dict(cfg) if isinstance(cfg, dict) else
                             {k: dict(getattr(cfg, k)) for k in ("generator", "judge", "agent")}),
        "image_budget_unit": "request_attempt_including_failed_retry",
        "implementation_round": "round3_observation_reuse_and_group_evidence",
        "judge_observation_protocol": "grounded-v2",
        "provenance": collect_provenance(data_path, prompt_ids),
    }
    meta.update(extra or {})
    source = (extra or {}).get("initial_trajectory") or (extra or {}).get("cli", {}).get("initial_trajectory")
    if source:
        meta["provenance"]["initial_trajectory_sha256"] = digest_file(source)
    meta = redact(meta)
    meta["effective_config_sha256"] = digest_json(meta["effective_config"])
    with open(os.path.join(run_dir, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    return meta


def _experiment_of(dirname):
    """从 20260115-164512_main_loop 或 ..._main_loop_2 里取出实验名。"""
    parts = dirname.split("_")
    if len(parts) < 3:
        return dirname
    name = "_".join(parts[1:])
    tail = name.rsplit("_", 1)
    if len(tail) == 2 and tail[1].isdigit():
        return tail[0]
    return name


def find_runs(base, names=None):
    """把「实验名」解析成实际目录；同名取最新一次。"""
    if not os.path.isdir(base):
        return {}
    dirs = sorted(d for d in os.listdir(base)
                  if os.path.isdir(os.path.join(base, d)))
    if not names:
        return {d: os.path.join(base, d) for d in dirs}
    out = {}
    for name in names:
        if os.path.isdir(os.path.join(base, name)):
            out[name] = os.path.join(base, name)
            continue
        hits = [d for d in dirs if _experiment_of(d) == name]
        if hits:
            out[name] = os.path.join(base, hits[-1])
    return out
