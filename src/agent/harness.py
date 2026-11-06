import dataclasses
import json
import os
import time

from ..core.errors import HarnessError, classify
from ..core.execution import bind_executor
from ..core.images import mirror
from ..verifier.vector import SatisfactionVector
from ..verifier.acceptance import assess, final_selection
from ..verifier.observation import target_change, protocol_blocked, repair_feedback
from ..verifier.quality import QualityReviewer
from .instructions import grounded_edit, source_verdict
from .auditor import UncertaintyAuditor, apply_override
from .diagnosis import LLMDiagnoser, RuleDiagnoser
from .loop import AgentLoop
from .loop_policy import LoopPolicy
from .modules import ParseModule, RepairModule, VerifyDiagnoseModule
from .rewrite import IdentityRewriter, Rewriter, validate_rewrites
from .runstate import Round, Workspace
from .strategy import Planner, RandomPolicy, RulePolicy
from .tools import build_tools

PRESERVE = ("Only change what is needed. Keep the existing subjects, framing, "
            "background and lighting consistent.")


class Harness:
    """编排三个核心模块；修复阶段可切换规则策略或模型驱动的循环。

    agent.mode:
      loop —— 模型通过工具自主决策（默认）
      rule —— 依赖感知规则策略（消融）
    """

    def __init__(self, gen, judge, parser, chat, cfg, outdir, ledger=None):
        self.acfg = cfg.agent
        self.backend = gen
        self.gen = gen
        self.judge = judge
        self.chat = chat
        self.outdir = outdir
        self.external_ledger = ledger
        self.mode = str(self.acfg.get("mode", "rule")).lower()
        self.rewrite_policy = self.acfg.get("rewrite_policy", "guarded")
        if self.rewrite_policy not in ("original", "guarded"):
            raise ValueError("rewrite_policy must be original or guarded")

        use_llm_diag = self.acfg.get("llm_diagnose", False)
        ab = self.acfg.ablation
        if self.mode == "loop" and chat is None:
            raise ValueError("agent.mode=loop 需要真实 chat")
        if (ab.planner or use_llm_diag) and chat is None:
            raise ValueError("planner / llm_diagnose 需要真实 chat")

        self.rewriter = Rewriter(chat, self.acfg.rewrites) if chat else IdentityRewriter()
        self.diagnoser = LLMDiagnoser(chat) if use_llm_diag else RuleDiagnoser()

        self.parse_mod = ParseModule(parser)
        self.verify_mod = VerifyDiagnoseModule(judge, self.diagnoser,
                                               enabled=not ab.no_diagnose)
        self.repair_mod = RepairModule(
            Planner(chat) if ab.planner
            else RandomPolicy() if ab.random_policy
            else RulePolicy(self.acfg.max_repair))

        self.validate_final = self.acfg.get("validate_final", True)
        self.llm_diagnose = use_llm_diag
        self.auditor = (UncertaintyAuditor(chat, self.acfg.get("audit_rounds", 2))
                        if self.acfg.get("uncertainty_override", True) else None)
        self.ctx = {"gen": gen, "judge": judge, "constraints": lambda: (),
                    "rounds": lambda: (), "ledger": lambda: None}

    # ------------------------------------------------------------------ run

    def run(self, prompt, prompt_id="", method="agent", atom_count=None, initial_image="", initial_constraints=None):
        ws = Workspace(prompt, ledger=self.external_ledger)
        if hasattr(self.judge, "traces"):
            self.judge.traces = []
        ws.atom_count = atom_count
        ws.budget = int(self.acfg.get("budget", 8))
        from ..core.provenance import digest_json, digest_file
        ws.provenance = {"prompt_sha256": digest_json(prompt), "initial_source": "reused" if initial_image else "generated",
                         "initial_image_reference_sha256": digest_json(initial_image) if initial_image else None,
                         "initial_image_sha256": digest_file(initial_image) if initial_image else None,
                         "configured_image_budget": ws.budget, "rewrites": []}
        if initial_image:
            # The reused initial image reserves one comparison slot, but is not
            # misreported as a new paid request.
            ws.budget = max(ws.budget - 1, 0)
        ws.provenance["actual_request_limit"] = ws.budget
        ws.provenance["rewrite_policy"] = self.rewrite_policy
        from ..core.images import as_image_ref
        ws._initial_image = as_image_ref(initial_image) if initial_image else ""
        ws._initial_constraints = initial_constraints
        self._bind_ledger(ws.ledger)
        ws.ledger.record("run_started", mode=self.mode, budget=ws.budget)
        self.gen = bind_executor(self.backend, ws.ledger, ws.budget)
        qcfg = self.acfg.get("quality", {})
        self.quality = QualityReviewer(self.chat, ws.ledger, qcfg.get("enabled", False), qcfg.get("max_calls", 0))
        self.ctx["gen"] = self.gen
        self.ctx["prompt"] = lambda: ws.prompt
        self.ctx["feedback"] = lambda: ws.current_feedback
        try:
            self._loop(ws)
        except Exception as e:
            ws.errors.append(str(classify(e, stage="loop")))
            ws.ledger.record("run_exception", error=classify(e, "loop").to_dict())
            ws.stop_reason = ws.stop_reason or "error"
        from copy import deepcopy
        ws.judge_traces = deepcopy(getattr(self.judge, "traces", []))
        best = ws.best_round()
        if not any(r.image == ws.final_image for r in ws.rounds):
            if best:
                ws.final_image = best.image
        selected = final_selection(ws.constraints, [dataclasses.asdict(r) for r in ws.rounds],
                                   ws.final_image)
        ws.selected_round_id = selected["selected_round_id"]
        ws.final_verdicts = selected["final_verdicts"]
        ws.final_validation = selected["final_validation"]
        ws.accepted = selected["accepted"]
        ws.final_quality = next((r.quality for r in reversed(ws.rounds) if r.image == ws.final_image),
                                {"status": "not_evaluated"})
        if ws.final_validation["complete"] and ws.current_feedback.get("image") != ws.final_image:
            selected_index = int(ws.selected_round_id.removeprefix("round_"))
            row = ws.rounds[selected_index]
            v = SatisfactionVector.from_dicts(ws.final_verdicts)
            ws.current_feedback = {"verified": True, "image": ws.final_image,
                                   "coverage": v.coverage_ratio(), "blocking": v.blocking_ids(),
                                   "unlocalizable": sum(d.get("localizable") is False
                                                        for d in row.diagnosis),
                                   "verdicts": ws.final_verdicts, "diagnosis": row.diagnosis,
                                   **repair_feedback(v),
                                   "accepted": ws.accepted, "regressed": [], "newly_satisfied": []}
        if ws.accepted:
            ws.stop_reason = "accepted"
        ws.ledger.record("run_finished", stop_reason=ws.stop_reason, accepted=ws.accepted,
                         final_image=ws.final_image, selected_round_id=ws.selected_round_id)
        try:
            self.save(ws, prompt_id, method)
        except Exception as exc:
            ws.ledger.record("save_failed", error=classify(exc, "save").to_dict())
            raise HarnessError(f"轨迹保存失败: {exc}", "save_failed") from exc
        return ws

    def _loop(self, ws):
        # ① 约束解析（一次 → 冻结）
        print("[parse] extracting constraints", flush=True)
        if ws._initial_constraints is not None:
            from .modules.parse import freeze
            ws.constraints = freeze(ws._initial_constraints)
        else:
            ws.constraints = self._safe("parse", lambda: self.parse_mod.run(ws.prompt), (), ws)
            self._record_call(ws)
        if ws._initial_constraints is None:
            ws.entities = list(getattr(self.parse_mod.parser, "last_entities", []))
            from copy import deepcopy
            ws.parse_trace = deepcopy(getattr(self.parse_mod.parser, "last_trace", {}))
        else:
            ws.parse_trace = {"status": "reused_constraints", "requests": []}
            entities = {}
            for c in ws.constraints:
                for eid, label in ((c.subject_id, c.subject), (c.reference_id, c.reference), (c.object_id, c.action_object)):
                    if eid:
                        entities[eid] = {"entity_id": eid, "description": label, "kind": "reused_binding"}
            ws.entities = list(entities.values())
        from ..core.provenance import digest_json
        ws.provenance["constraints_sha256"] = digest_json([c.to_dict() for c in ws.constraints])
        if assess(ws.constraints, []).reason in ("empty_constraints", "duplicate_constraint_id", "invalid_id"):
            ws.stop_reason = "parse_failed"
            return
        self.ctx["constraints"] = lambda: ws.constraints
        self.ctx["rounds"] = lambda: list(ws.rounds)
        self.ctx["ledger"] = lambda: ws.ledger

        if not self.acfg.ablation.no_rewrites and not ws._initial_image and self.rewrite_policy == "guarded":
            proposed = self._safe("rewrite", lambda: self.rewriter.rewrite(ws.prompt), [], ws)
            self._record_call(ws)
            ws.rewrites, ws.provenance["rewrites"] = validate_rewrites(ws.prompt, proposed)

        initial_prompt = ws.best_rewrite() or ws.prompt
        ws.provenance["initial_executed_prompt"] = initial_prompt if not ws._initial_image else None
        image = ws._initial_image or self._generate_with_retry(ws, initial_prompt)
        ws.final_image = image
        if not image:
            ws.stop_reason = "generate_failed"
            return

        if self.mode == "loop":
            self._run_agent_loop(ws, image)
        else:
            self._run_rule_loop(ws, image)

    def _generate_with_retry(self, ws, prompt, times=2):
        """初始生成失败重试：网络抖动不该报废整条实验。

        每次尝试都真实调用了一次图像模型，所以逐次记账——
        重试花掉的也是钱，不能只记一次。
        """
        for attempt in range(times):
            if ws.ledger.exec >= ws.budget:
                break
            print(f"[generate] attempt={attempt + 1} used={ws.ledger.exec}/{ws.budget}", flush=True)
            img = self._safe("generate", lambda: self.gen.generate(prompt), "", ws)
            if img:
                return img
            if attempt + 1 < times:
                time.sleep(1.5)
        return ""

    # ------------------------------------------------- 模型驱动（主路径）

    def _run_agent_loop(self, ws, image):
        tools = build_tools(self.ctx)
        loop = AgentLoop(self.chat, tools, LoopPolicy())

        vector = self._safe("verify",
                            lambda: self.verify_mod.check(image, ws.constraints),
                            SatisfactionVector(), ws)
        self._record_call(ws)
        if not assess(ws.constraints, vector).complete:
            ws.stop_reason = "verify_failed"
            return

        # 初始生成已经花掉若干次（含失败重试），剩余预算交给模型自己支配
        spent = ws.ledger.exec
        policy = LoopPolicy(action_budget=max(ws.budget - spent, 0),
                            max_model_turns=int(self.acfg.get("max_model_turns", 12)),
                            executor=self.gen,
                            max_target_strategy_failures=int(self.acfg.get("target_strategy_patience", 2)),
                            max_branch_roots=int(self.acfg.get("max_branch_roots", 3)))
        policy.best_image = image
        loop.policy = policy
        diagnoses = self._safe("diagnose",
                               lambda: self.verify_mod.diagnose(vector, ws.constraints, ws.transitions), [], ws)
        policy.observe(vector.coverage_ratio(), len(vector.blocking()),
                       _count_unlocalizable(diagnoses))
        ws.rounds.append(Round(0, image, vector.to_dicts(), {"kind": "initial"},
                               vector.blocking_ids(), [d.to_dict() for d in diagnoses],
                               "初始生成"))
        ws.rounds[-1].quality = self.quality.review(image)
        if protocol_blocked(vector):
            ws.stop_reason = "observation_invalid"
            ws.ledger.record("observation_protocol_failed", image=image)
            return
        if self._validate(ws, vector):
            ws.accepted = True
            ws.stop_reason = "accepted"
            return
        state = _render_state(ws.prompt, ws.constraints, vector, diagnoses,
                              self.acfg.budget, image)

        # 在线判定：每次工具产新图就立刻校验，结果回灌给循环用于进度跟踪
        records = {}

        def feedback(img, v, dx, previous=None):
            before = {x["constraint_id"] for x in (previous or {}).get("verdicts", [])
                      if x["state"] == "satisfied"}
            after = {x.constraint_id for x in v if x.state.value == "satisfied"}
            return {"verified": True, "image": img,
                    "coverage": v.coverage_ratio(), "blocking": v.blocking_ids(),
                    "unlocalizable": _count_unlocalizable(dx),
                    "verdicts": v.to_dicts(), "diagnosis": _diagnosis_view(dx),
                    "newly_satisfied": sorted(after - before),
                    "regressed": sorted(before - after),
                    "observation_invalid": protocol_blocked(v),
                    **repair_feedback(v),
                    "accepted": self._validate(ws, v)}

        records[image] = feedback(image, vector, diagnoses)
        ws.current_feedback = records[image]

        def judge_now(img, tool_name="", args=None):
            if img in records:
                info = dict(records[img])
                if tool_name == "edit":
                    source = records.get((args or {}).get("image"), {})
                    cid = (args or {}).get("constraint_id")
                    a = next((x for x in source.get("verdicts", []) if x["constraint_id"] == cid), None)
                    b = next((x for x in info["verdicts"] if x["constraint_id"] == cid), None)
                    info["target_progress"] = target_change(a, b)
                    before = {x["constraint_id"] for x in source.get("verdicts", [])
                              if x["state"] == "satisfied"}
                    after = {x["constraint_id"] for x in info["verdicts"] if x["state"] == "satisfied"}
                    info["regressed"] = sorted(before - after)
                ws.current_feedback = info
                return info
            parent_image = (args or {}).get("image", ws.current_feedback.get("image", ""))
            previous = records.get(parent_image, ws.current_feedback)
            v = self._safe("verify", lambda: self.verify_mod.check(img, ws.constraints),
                           SatisfactionVector(), ws)
            self._record_call(ws)
            validation = assess(ws.constraints, v)
            if not validation.complete:
                ws.ledger.record("candidate_unverified", image=img, operation=tool_name,
                                 arguments=args or {}, reason=validation.reason)
                return {"verified": False, "image": img,
                        "error": "New image verification failed; no old score is inherited"}
            v = self._maybe_override(ws, img, v)
            d = self._safe("diagnose",
                           lambda: self.verify_mod.diagnose(v, ws.constraints, ws.transitions), [], ws)
            info = feedback(img, v, d, previous)
            cid = (args or {}).get("constraint_id")
            before_target = next((x for x in previous.get("verdicts", [])
                                  if x["constraint_id"] == cid), None)
            after_target = next((x for x in info["verdicts"] if x["constraint_id"] == cid), None)
            info["target_progress"] = target_change(before_target, after_target) if cid else {}
            info["parent_image"] = parent_image
            records[img] = info
            ws.current_feedback = info
            cov = v.coverage()
            kind = tool_name or "tool"
            if kind == "auto_rollback":
                note = f"检测到退化（{cov}/{len(v)}），已回滚到覆盖率最高的那张"
            else:
                note = f"{kind} → 覆盖率 {cov}/{len(v)}"
            ws.rounds.append(Round(len(ws.rounds), img, v.to_dicts(),
                                   {"kind": kind, "arguments": args or {},
                                    "constraint_id": (args or {}).get("constraint_id", "")},
                                   v.blocking_ids(), [x.to_dict() for x in d], note,
                                   parent_image=parent_image, regressed=info["regressed"],
                                   target_progress=info["target_progress"]))
            ws.rounds[-1].quality = self.quality.review(img)
            ws.final_image = img
            ws.accepted = info["accepted"]
            print(f"[verify] round={ws.rounds[-1].round_no} satisfied={cov}/{len(v)} "
                  f"blocking={v.blocking_ids()} regressed={info['regressed']}", flush=True)
            return info

        loop.on_verdict = judge_now
        out = loop.run(ws, state)
        ws.tool_history = out["history"]

        if out["stop_reason"] == "accepted":
            ws.accepted = True
            ws.stop_reason = "accepted"
            return

        ws.accepted = False

        # 任何非接受终止都交付历史最好那张，绝不交最差的
        best = ws.best_round()
        if best and best.image:
            ws.final_image = best.image
        elif policy.best_image:
            ws.final_image = policy.best_image
        if ws.final_image and ws.final_image != out["final_image"]:
            ws.errors.append(
                f"final_rollback: 交付历史最好的图（{ws.final_image[-40:]}），"
                f"而非最后一次尝试的（{out['final_image'][-40:]}）")
        ws.current_feedback = records.get(ws.final_image, {})
        ws.stop_reason = out["stop_reason"]

    # ------------------------------------------------- 规则策略（消融）

    def _run_rule_loop(self, ws, image):
        action = {"kind": "initial"}
        parent = ""
        for rnd in range(self.acfg.max_rounds + 1):
            vector = self._safe("verify", lambda: self.verify_mod.check(image, ws.constraints),
                                SatisfactionVector(), ws)
            self._record_call(ws)
            if not assess(ws.constraints, vector).complete:
                if parent:
                    ws.record_transition(parent, action, image)
                ws.stop_reason = "verify_failed"
                break
            vector = self._maybe_override(ws, image, vector)
            diagnoses = self._safe("diagnose", lambda: self.verify_mod.diagnose(vector, ws.constraints, ws.transitions), [], ws)
            if self.llm_diagnose and vector.blocking():
                self._record_call(ws)
            if parent:
                ws.record_transition(parent, action, image, vector.to_dicts())
            source = next((r for r in reversed(ws.rounds) if r.image == parent), None)
            before_sat = {v["constraint_id"] for v in source.verdicts if v["state"] == "satisfied"} if source else set()
            after_sat = {v.constraint_id for v in vector if v.state.value == "satisfied"}
            ws.rounds.append(Round(rnd, image, vector.to_dicts(), action,
                                   vector.blocking_ids(), [d.to_dict() for d in diagnoses],
                                   reason=action.get("reason") or action["kind"],
                                   parent_image=parent, regressed=sorted(before_sat - after_sat),
                                   quality=self.quality.review(image)))
            if protocol_blocked(vector):
                ws.stop_reason = "observation_invalid"
                ws.ledger.record("observation_protocol_failed", image=image)
                break
            if action["kind"] == "resample":
                ws.record_rewrite(action.get("executed_prompt", ""), ws.geomean_score(ws.rounds[-1]))
            if self._validate(ws, vector):
                ws.accepted, ws.final_image, ws.stop_reason = True, image, "accepted"
                return
            if ws.ledger.exec >= ws.budget:
                ws.stop_reason = "budget_exhausted"
                break
            if rnd >= self.acfg.max_rounds:
                ws.stop_reason = "max_rounds"
                break
            chosen = self.repair_mod.run(ws, vector, diagnoses)
            action = dataclasses.asdict(chosen)
            parent = image
            if chosen.kind == "edit":
                target = next((c for c in ws.constraints if c.id == chosen.constraint_id), None)
                if target is None:
                    raise HarnessError("Unknown edit target", "invalid_constraint")
                actual = grounded_edit(target, ws.constraints, observation=source_verdict(ws.rounds, parent, target.id))
                action["executed_instruction"] = actual
                image = self._safe("edit", lambda: self.gen.edit(parent, actual), "", ws)
            else:
                rewrite = ws.best_rewrite() or ws.prompt
                action["executed_prompt"] = rewrite
                image = self._safe("generate", lambda: self.gen.generate(rewrite), "", ws)
            if not image:
                ws.record_transition(parent, action, error="image_execution_failed")
                ws.stop_reason = "generate_failed"
                break
        best = ws.best_round()
        ws.final_image = best.image if best else ""

    def _step(self, ws, image, action):
        # Shared frozen-target construction also protects direct/legacy callers.
        if action.kind == "edit":
            target = next((c for c in ws.constraints if c.id == action.constraint_id), None)
            if target is None:
                raise HarnessError("Unknown edit target", "invalid_constraint")
            actual = grounded_edit(target, ws.constraints, observation=source_verdict(ws.rounds, image, target.id))
            return self._safe("edit", lambda: self.gen.edit(image, actual), "", ws)
        return self._safe("generate", lambda: self.gen.generate(ws.best_rewrite() or ws.prompt), "", ws)

    # -------------------------------------------------------------- helpers

    def _safe(self, stage, fn, default, ws):
        started = time.perf_counter()
        try:
            result = fn()
            ws.ledger.record("stage_finished", stage=stage,
                             duration_ms=round((time.perf_counter() - started) * 1000, 3))
            return result
        except Exception as e:
            ws.errors.append(str(classify(e, stage=stage)))
            ws.ledger.record("stage_failed", stage=stage, error=classify(e, stage).to_dict(),
                             duration_ms=round((time.perf_counter() - started) * 1000, 3))
            return default

    def _maybe_override(self, ws, image, vector):
        """受限存疑覆盖：连续多轮全是 uncertain 时，交给独立复核者裁决。"""
        if self.auditor is None:
            return vector
        if any(v.issues for v in vector.blocking()):
            ws.ledger.record("audit_skipped", reason="invalid_or_conflicting_observation")
            return vector
        if any(v.observation.get("protocol") in {"grounded-v1", "grounded-v2"} for v in vector.blocking()):
            ws.ledger.record("audit_skipped", reason="grounded_uncertainty_requires_observation_not_boolean_override")
            return vector
        try:
            result = self.auditor.audit(ws, image, ws.constraints, vector)
        except Exception as e:
            ws.errors.append(str(classify(e, stage="audit")))
            return vector
        if not result.passed:
            if result.reason and result.reason != "无持续 uncertain":
                ws.errors.append(f"audit: {result.reason}")
            return vector
        self._record_call(ws)
        ws.audits.append({"image": image, "flipped": result.flipped,
                          "reason": result.reason})
        return apply_override(vector, result.flipped)

    def _validate(self, ws, vector):
        result = assess(ws.constraints, vector)
        if not result.complete:
            ws.errors.append("validate: " + result.reason)
        return result.accepted

    def _record_call(self, ws):
        if not getattr(self.chat, "records_calls", False):
            ws.ledger.add_call()

    def _bind_ledger(self, ledger):
        if self.chat is not None and hasattr(self.chat, "ledger"):
            self.chat.ledger = ledger

    def save(self, ws, prompt_id, method):
        d = os.path.join(self.outdir, "trajectories")
        os.makedirs(d, exist_ok=True)
        stem = prompt_id or str(int(time.time() * 1000))
        rounds = [dataclasses.asdict(r) for r in ws.rounds]
        for index, row in enumerate(rounds):
            row["round_id"] = f"round_{index}"
        final_local = ""
        for r in rounds:
            if r["image"] and r["image"] == ws.final_image:
                final_local = r.get("local", "")
                break
        traj = {
            "prompt_id": prompt_id,
            "method": method,
            "mode": self.mode,
            "prompt": ws.prompt,
            "atom_count": ws.atom_count,
            "strategy": self.repair_mod.strategy if self.mode == "rule" else "model",
            "config": {
                "budget": self.acfg.budget,
                "max_rounds": self.acfg.max_rounds,
                "rewrites": self.acfg.rewrites,
                "max_repair": self.acfg.max_repair,
                "llm_diagnose": self.llm_diagnose,
                "validate_final": self.validate_final,
                "ablation": dict(self.acfg.ablation),
            },
            **ws.snapshot(),
            "rounds": rounds,
            "final_local": final_local,
        }
        path = os.path.join(d, f"{stem}.json")

        def checkpoint():
            traj["events"] = list(ws.ledger.events)
            traj["errors"] = list(ws.errors)
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(traj, f, ensure_ascii=False)
            os.replace(path + ".tmp", path)

        checkpoint()  # 先保存证据，下载失败不能抹掉轨迹。
        try:
            traj["rounds"] = self._mirror_rounds(ws, stem)
            traj["final_local"] = next((r["local"] for r in reversed(traj["rounds"])
                                        if r["image"] == ws.final_image), "")
        except Exception as exc:
            ws.errors.append(str(classify(exc, "mirror")))
            ws.ledger.record("mirror_failed", error=classify(exc, "mirror").to_dict())
        checkpoint()

    def _mirror_rounds(self, ws, stem):
        """每轮的图按「第几轮」编号存进 images/，轨迹里记下相对路径。"""
        out = []
        for index, r in enumerate(ws.rounds):
            item = dataclasses.asdict(r)
            item["round_id"] = f"round_{index}"
            item["local"] = mirror(r.image, self.outdir, f"{stem}_r{r.round_no}")
            if r.image and not item["local"]:
                ws.ledger.record("artifact_missing", image=r.image, round_id=item["round_id"])
            out.append(item)
        return out


def _count_unlocalizable(diagnoses):
    """诊断判定「改不动」的条数，交给策略决定要不要换底图。"""
    return sum(1 for d in (diagnoses or [])
               if getattr(d, "localizable", True) is False)


def _diagnosis_view(diagnoses):
    """把诊断整理成模型能照做的形式。

    localizable 是内部术语，模型看到 false 也不知道该干什么；
    这里翻译成一句明确的下一步，并分好可改 / 不可改两组。
    """
    fixable, hopeless = [], []
    out = []
    for d in diagnoses or []:
        item = d.to_dict() if hasattr(d, "to_dict") else dict(d)
        cid = item.get("constraint_id", "")
        if item.get("localizable") is False:
            hopeless.append(cid)
            item["下一步"] = ("局部修复可能较难；不要再用 edit 重复相同方案。"
                              "结合证据考虑 generate，不能仅因静止断言不可修复")
        else:
            fixable.append(cid)
            item["下一步"] = "用 edit 按 edit_instruction 改这一条"
        out.append(item)
    return {"逐条": out, "建议尝试编辑": fixable, "建议评估替代路线": hopeless}


def _render_state(prompt, constraints, vector, diagnoses, budget, image=""):
    """给模型的初始状态：提示、冻结约束、满足度向量、诊断、当前图、预算。"""
    return json.dumps({
        "原始提示": prompt,
        "冻结约束": [c.to_dict() for c in constraints],
        "当前图url": image,
        "满足度向量": [
            {"constraint_id": v.constraint_id, "state": v.state.value,
             "score": v.score, "evidence": v.evidence}
            for v in vector
        ],
        "阻塞约束": vector.blocking_ids(),
        "修复目标与报告问题": repair_feedback(vector),
        "根因诊断": _diagnosis_view(diagnoses),
        "预算": {"图像执行上限": budget, "已用": 1},
        "说明": ("约束已冻结不可修改。调用工具时必须使用上面「当前图url」里的真实地址，"
                 "不要自己编造 URL。把这张图修到全部满足。"),
    }, ensure_ascii=False)
