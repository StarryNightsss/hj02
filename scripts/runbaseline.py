import argparse
import json
import os
import time

from src.core.config import load as load_cfg, root
from src.core.errors import classify
from src.core.images import mirror
from src.core.ledger import Ledger
from src.core.llm import build_chat
from src.core.rundir import make_run_dir, write_meta
from src.gen.factory import build_generator
from src.data.loader import load_jsonl
from src.data.parser import Parser
from src.verifier.judge import VLMJudge
from src.verifier.acceptance import final_selection
from src.baselines.baselines import run_bestofn, run_direct
from src.verifier.quality import QualityReviewer

RETRY = 2
BACKOFF = 1.5


def _run(fn, *a):
    """基线函数内部已带重试与记账，这里只负责把异常转成 err。"""
    try:
        return fn(*a), None
    except Exception as e:
        return None, classify(e, "baseline")


def with_retry(fn, *a, **kw):
    """可重试错误自动重试，避免一次网络抖动报废整条实验。"""
    for attempt in range(RETRY + 1):
        try:
            return fn(*a, **kw), None
        except Exception as e:
            err = classify(e, "baseline")
            if err.retryable and attempt < RETRY:
                time.sleep(BACKOFF)
                continue
            return None, err
    return None, None


def save(outdir, traj, name):
    d = os.path.join(outdir, "trajectories")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, name), "w", encoding="utf-8") as f:
        json.dump(traj, f, ensure_ascii=False)


def candidate_rows(cands, outdir, pid, selected_image=None):
    """把候选转成轨迹里的轮次，并保存每张图。"""
    rows, selected = [], ""
    best = (next((c for c in cands if c["image"] == selected_image), None) if selected_image
            else max(cands, key=lambda c: (c["satisfied"], -c["index"])) if cands else None)
    for c in cands:
        picked = best is not None and c["index"] == best["index"]
        local = mirror(c["image"], outdir, f"{pid}_r1_c{c['index']}")
        if picked:
            selected = local
        rows.append({
            "round_no": 1,
            "candidate": c["index"],
            "image": c["image"],
            "local": local,
            "selected": picked,
            "quality": c.get("quality", {"status": "not_evaluated"}),
            "satisfied": c["satisfied"],
            "verdicts": [v.to_dict() for v in c["verdicts"]],
            "action": {"kind": "candidate"},
            "blocking": [v.constraint_id for v in c["verdicts"] if v.state.value != "satisfied"],
            "diagnosis": [],
            "reason": f"候选 {c['index']}，满足 {c['satisfied']}/{len(c['verdicts'])}",
        })
    return rows, selected, (best["index"] if best else 0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config/config.yaml")
    ap.add_argument("--exp", required=True)
    ap.add_argument("--split", default="test", choices=["dev", "test"])
    ap.add_argument("--method", default="b1", choices=["b0", "b1"])
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--generator", default=None)
    args = ap.parse_args()

    cfg = load_cfg(args.config)
    provider = args.generator or cfg.generator.provider
    cfg["generator"]["provider"] = provider
    gen = build_generator(cfg, provider)
    chat = build_chat(cfg)
    judge, parser = VLMJudge(chat), Parser(chat)

    outdir = make_run_dir(root(cfg.runs.dir), args.exp)
    data_path = root(f"data/processed/{args.split}.jsonl")
    items = load_jsonl(data_path, args.limit)
    write_meta(outdir, cfg, args.exp,
               {"method": args.method, "split": args.split, "limit": args.limit, "cli": vars(args)},
               data_path=data_path, prompt_ids=[it["id"] for it in items])

    for it in items:
        ledger, errors, pid = Ledger(), [], it["id"]
        chat.ledger = ledger
        qcfg = cfg.get("agent", {}).get("quality", {})
        quality = QualityReviewer(chat, ledger, qcfg.get("enabled", False), qcfg.get("max_calls", 0))
        constraints, err = with_retry(parser.parse, it["prompt"])
        if err or not constraints:
            save(outdir, _failed(it, args.method, errors + [str(err or "parse 返回空")], ledger),
                 f"{pid}.json")
            continue

        if args.method == "b0":
            img, err = _run(run_direct, gen, it["prompt"], ledger)
            cands = []
        else:
            result, err = _run(run_bestofn, gen, judge, it["prompt"],
                               constraints, cfg.baseline.n, ledger, quality)
            img, cands = result if result else ("", [])
        if err or not img:
            save(outdir, _failed(it, args.method, errors + [str(err or "生成失败")],
                                 ledger, constraints), f"{pid}.json")
            continue

        if args.method == "b0":
            verdicts, err = with_retry(
                lambda: [v.to_dict() for v in judge.verify(img, constraints)])
            if err or not verdicts:
                save(outdir, _failed(it, args.method, errors + [str(err or "判定返回空")],
                                     ledger, constraints, img), f"{pid}.json")
                continue
            local = mirror(img, outdir, f"{pid}_r1_c1")
            rows = [{
                "round_no": 1, "candidate": 1, "image": img, "local": local,
                "selected": True, "quality": quality.review(img),
                "satisfied": sum(1 for v in verdicts if v["state"] == "satisfied"),
                "verdicts": verdicts, "action": {"kind": "b0"},
                "blocking": [], "diagnosis": [], "reason": "",
            }]
            selected, selected_index = local, 1
        else:
            rows, selected, selected_index = candidate_rows(cands, outdir, pid, img)
            # 候选已经判过一次，直接沿用那次结论。
            # 对同一张图再判一遍会因 VLM 抖动产生矛盾的结论（判过的 10/10 变成失败）。

        for index, row in enumerate(rows):
            row["round_id"] = f"round_{index}"
        selection = final_selection(constraints, rows, img)
        ok = selection["accepted"]
        save(outdir, {
            "prompt_id": pid, "method": args.method, "atom_count": it.get("atom_count"),
            "prompt": it["prompt"],
            "constraints": [c.to_dict() for c in constraints],
            "accepted": ok, "final_image": img, "final_local": selected,
            "selected_index": selected_index,
            "final_quality": next((r.get("quality", {"status": "not_evaluated"}) for r in rows if r["selected"]), {"status": "not_evaluated"}),
            "stop_reason": "accepted" if ok else args.method + "_done",
            "errors": errors, "rounds": rows, "ledger": ledger.summary(),
            "events": ledger.events, **selection,
        }, f"{pid}.json")

    print(f"done: {os.path.relpath(outdir, root())}")


def _failed(it, method, errors, ledger, constraints=None, img=""):
    return {"prompt_id": it["id"], "method": method, "atom_count": it.get("atom_count"),
            "prompt": it["prompt"],
            "constraints": [c.to_dict() for c in (constraints or [])],
            "accepted": False, "final_image": img, "final_local": "",
            "selected_index": 0, "stop_reason": "error", "errors": errors, "rounds": [],
            "ledger": ledger.summary(), "events": ledger.events,
            **final_selection(constraints or [], [], img)}


if __name__ == "__main__":
    main()
