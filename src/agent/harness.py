import dataclasses
import json
import time

from ..core.errors import HarnessError, classify
from ..core.execution import bind_executor
from ..core.rundir import save_trajectory
from ..verifier.vector import SatisfactionVector
from ..verifier.acceptance import assess, final_selection
from ..verifier.observation import target_change, protocol_blocked, repair_feedback, satisfaction_delta
from ..verifier.quality import QualityReviewer
from .diagnosis import LLMDiagnoser, RuleDiagnoser, diagnose_vector
from .loop import AgentLoop
from .loop_policy import LoopPolicy
from ..data.constraints import freeze
from ..verifier.service import VerificationService
from .strategy.base import choose_repair
from ..runstate import Round, Workspace
from .strategy import RulePolicy
from .tools import build_tools

class Harness:
    """编排三个核心模块；修复阶段可切换规则策略或模型驱动的循环。

    agent.mode:
      loop —— 模型通过工具自主决策（默认）
      rule —— 依赖感知规则策略（消融）
    """

    def __init__(self, gen, judge, parser, chat, cfg, outdir, ledger=None):
        self.acfg = cfg.agent
        from ..core.config import validate_agent
        validate_agent(self.acfg)
        self.backend = gen
        self.gen = gen
        self.judge = judge
        self.chat = chat
        self.outdir = outdir
        from ..editing.service import EditService
        import os
        self.editor = EditService(gen, os.path.join(outdir, "local_edits"), self.acfg.get("local_edit", {}))
        self.external_ledger = ledger
        self.mode = str(self.acfg.get("mode", "rule")).lower()
        use_llm_diag = self.acfg.get("llm_diagnose", False)
        if (self.mode == "loop" or use_llm_diag) and chat is None:
            raise ValueError("loop / llm_diagnose requires chat")
        self.parser = parser
        self.verifier = VerificationService(judge)
        self.diagnoser = LLMDiagnoser(chat) if use_llm_diag else RuleDiagnoser()
        self.decider = RulePolicy(self.acfg.max_repair)
        self.llm_diagnose = use_llm_diag
        self.ctx = {"gen": gen, "judge": judge, "constraints": lambda: (),
                    "rounds": lambda: (), "ledger": lambda: None}

    # ------------------------------------------------------------------ run

    def run(self, prompt, prompt_id="", method="agent", atom_count=None, initial_image="", initial_constraints=None, task_metadata=None, prepared_task=None):
        ws = Workspace(prompt, ledger=self.external_ledger)
        if hasattr(self.judge, "traces"):
            self.judge.traces = []
        ws.atom_count = atom_count
        ws.budget = int(self.acfg.get("budget", 8))
        from ..core.provenance import digest_json, digest_file
        ws.provenance = {"prompt_sha256": digest_json(prompt), "initial_source": "reused" if initial_image else "generated",
                         "initial_image_reference_sha256": digest_json(initial_image) if initial_image else None,
                         "initial_image_sha256": digest_file(initial_image) if initial_image else None,
                         "configured_image_budget": ws.budget}
        ws.provenance.update(task_metadata or {})
        if initial_image:
            # The reused initial image reserves one comparison slot, but is not
            # misreported as a new paid request.
            ws.budget = max(ws.budget - 1, 0)
        ws.provenance["actual_request_limit"] = ws.budget
        from ..core.images import as_image_ref
        ws._initial_image = as_image_ref(initial_image) if initial_image else ""
        ws._initial_constraints = initial_constraints
        ws._prepared_task = prepared_task
        ws.ledger.record("run_started", mode=self.mode, budget=ws.budget)
        self._setup_workspace(ws)
        try:
            self._loop(ws)
        except Exception as e:
            ws.errors.append(str(classify(e, stage="loop")))
            ws.ledger.record("run_exception", error=classify(e, "loop").to_dict())
            ws.stop_reason = ws.stop_reason or "error"
        return self._finish(ws, prompt_id, method)

    def _setup_workspace(self, ws, allowance=None):
        self._bind_ledger(ws.ledger)
        self.verifier.ledger = ws.ledger
        self.gen = bind_executor(self.backend, ws.ledger, ws.budget if allowance is None else allowance)
        from ..editing.service import EditService
        import os
        self.editor = EditService(self.gen, os.path.join(self.outdir, "local_edits"),
                                  self.acfg.get("local_edit", {}))
        self.ctx["editor"] = self.editor
        self.ctx["route_mode"] = self.editor.config["mode"]
        qcfg = self.acfg.get("quality", {})
        self.quality = QualityReviewer(self.chat, ws.ledger, qcfg.get("enabled", False), qcfg.get("max_calls", 0))
        self.ctx["gen"] = self.gen
        self.ctx["prompt"] = lambda: ws.prompt
        self.ctx["feedback"] = lambda: ws.current_feedback
        self.ctx["constraints"] = lambda: ws.constraints
        self.ctx["rounds"] = lambda: ws.rounds
        self.ctx["ledger"] = lambda: ws.ledger

    def _finish(self, ws, prompt_id, method):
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

    def resume_rule(self, checkpoint, task_metadata=None):
        from copy import deepcopy
        from ..core.retry import retry_call
        from ..agent.instructions import source_verdict
        if self.mode != "rule":
            raise ValueError("Recovery supports rule mode only")
        ws = checkpoint.workspace
        ws.provenance.update(task_metadata or {})
        if hasattr(self.judge, "traces"):
            self.judge.traces = deepcopy(ws.judge_traces)
        self._setup_workspace(ws, ws.budget - ws.ledger.exec)
        self.quality.calls = sum(e["event"] == "quality_started" for e in ws.ledger.events)
        self.quality.cache = {r.image: r.quality for r in ws.rounds if r.quality.get("status") != "not_evaluated"}
        ws.ledger.record("run_resumed", source=str(checkpoint.source), used=ws.ledger.exec, limit=ws.budget)
        action = deepcopy(checkpoint.action)
        def execute():
            if checkpoint.receipt:
                parent = next(r for r in ws.rounds if r.image == checkpoint.parent)
                target = next(c for c in ws.constraints if c.id == action["constraint_id"])
                return self.editor.local.resume_edit(checkpoint.receipt, target, parent,
                    source_verdict(ws.rounds, checkpoint.parent, target.id))
            return {"image": self.gen.edit(checkpoint.parent, checkpoint.instruction),
                    "executed_instruction": checkpoint.instruction,
                    "local_edit": {"mode": "whole_image", "executed_mode": "whole"}}
        # The archived request already failed once: this is its single retry.
        result = self._safe("resume_edit", lambda: retry_call(execute, stage="edit", attempts=1), None, ws)
        try:
            if result:
                action.update({k: v for k, v in result.items() if k != "image"})
                action["resumed_request"] = True
                self._run_rule_loop(ws, result["image"], initial_action=action, parent=checkpoint.parent,
                                    start_round=max(r.round_no for r in ws.rounds) + 1)
            else:
                ws.record_transition(checkpoint.parent, action, error="resumed_edit_failed")
                ws.stop_reason = "resume_edit_failed"
                best = ws.best_round()
                ws.final_image = best.image if best else checkpoint.parent
        except Exception as exc:
            ws.errors.append(str(classify(exc, "resume")))
            ws.stop_reason = "resume_failed"
            best = ws.best_round()
            ws.final_image = best.image if best else checkpoint.parent
        return self._finish(ws, checkpoint.source.stem, "rule")

    def _loop(self, ws):
        # ① 约束解析（一次 → 冻结）
        print("[parse] extracting constraints", flush=True)
        if ws._initial_constraints is not None:
            ws.constraints = freeze(ws._initial_constraints)
        else:
            ws.constraints = self._safe("parse", lambda: freeze(self.parser.parse(ws.prompt)), (), ws)
            self._record_call(ws)
        if ws._initial_constraints is None:
            ws.entities = list(getattr(self.parser, "last_entities", []))
            from copy import deepcopy
            ws.parse_trace = deepcopy(getattr(self.parser, "last_trace", {}))
        else:
            ws.parse_trace = {"status": "reused_constraints", "requests": []}
            entities = {}
            for c in ws.constraints:
                for eid, label in ((c.subject_id, c.subject), (c.reference_id, c.reference), (c.object_id, c.action_object)):
                    if eid:
                        entities[eid] = {"entity_id": eid, "description": label, "kind": "reused_binding"}
            ws.entities = list(entities.values())
        from ..data.taskset import constraint_signature
        ws.provenance["constraints_sha256"] = constraint_signature(ws.constraints)
        if ws._prepared_task:
            ws.entities = ws._prepared_task.get("entities", [])
            ws.parse_trace = {"status": "prepared", "taskset_sha256": ws.provenance.get("taskset_sha256")}
        if assess(ws.constraints, []).reason in ("empty_constraints", "duplicate_constraint_id", "invalid_id"):
            ws.stop_reason = "parse_failed"
            return
        self.ctx["constraints"] = lambda: ws.constraints
        self.ctx["rounds"] = lambda: list(ws.rounds)
        self.ctx["ledger"] = lambda: ws.ledger

        initial_prompt = ws.prompt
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
        from ..core.retry import retry_call
        return self._safe("generate", lambda: retry_call(lambda: self.gen.generate(prompt),
                          stage="generate", attempts=times), "", ws)

    # ------------------------------------------------- 模型驱动（主路径）

    def _run_agent_loop(self, ws, image):
        tools = build_tools(self.ctx)
        loop = AgentLoop(self.chat, tools, LoopPolicy())
        loop.edit_config_mode = self.editor.config["mode"]

        vector = self._verify(ws, image)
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
                               lambda: self._diagnose(ws, vector), [], ws)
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
            return {"verified": True, "image": img,
                    "coverage": v.coverage_ratio(), "blocking": v.blocking_ids(),
                    "unlocalizable": _count_unlocalizable(dx),
                    "verdicts": v.to_dicts(), "diagnosis": _diagnosis_view(dx),
                    **satisfaction_delta((previous or {}).get("verdicts", []), v),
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
                    info["regressed"] = satisfaction_delta(source.get("verdicts", []), info["verdicts"])["regressed"]
                ws.current_feedback = info
                return info
            parent_image = (args or {}).get("image", ws.current_feedback.get("image", ""))
            previous = records.get(parent_image, ws.current_feedback)
            v = self._verify(ws, img)
            validation = assess(ws.constraints, v)
            if not validation.complete:
                ws.ledger.record("candidate_unverified", image=img, operation=tool_name,
                                 arguments=args or {}, reason=validation.reason)
                return {"verified": False, "image": img,
                        "error": "New image verification failed; no old score is inherited"}
            d = self._safe("diagnose",
                           lambda: self._diagnose(ws, v), [], ws)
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
                                    "local_edit": (args or {}).get("local_edit"),
                                    "constraint_id": (args or {}).get("constraint_id", "")},
                                   v.blocking_ids(), [x.to_dict() for x in d], note,
                                   parent_image=parent_image, regressed=info["regressed"],
                                   target_progress=info["target_progress"], verified=not info["observation_invalid"]))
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

    def _run_rule_loop(self, ws, image, *, initial_action=None, parent="", start_round=0):
        action = initial_action or {"kind": "initial"}
        for rnd in range(start_round, self.acfg.max_rounds + 1):
            vector = self._verify(ws, image)
            if not assess(ws.constraints, vector).complete:
                if parent:
                    ws.record_transition(parent, action, image)
                ws.stop_reason = "verify_failed"
                break
            diagnoses = self._safe("diagnose", lambda: self._diagnose(ws, vector), [], ws)
            if self.llm_diagnose and vector.blocking():
                self._record_call(ws)
            if parent:
                ws.record_transition(parent, action, image, vector.to_dicts())
            source = next((r for r in reversed(ws.rounds) if r.image == parent), None)
            delta = satisfaction_delta(source.verdicts if source else [], vector)
            ws.rounds.append(Round(rnd, image, vector.to_dicts(), action,
                                   vector.blocking_ids(), [d.to_dict() for d in diagnoses],
                                   reason=action.get("reason") or action["kind"],
                                   parent_image=parent, regressed=delta["regressed"],
                                   quality=self.quality.review(image)))
            if protocol_blocked(vector):
                ws.stop_reason = "observation_invalid"
                ws.ledger.record("observation_protocol_failed", image=image)
                break
            if self._validate(ws, vector):
                ws.accepted, ws.final_image, ws.stop_reason = True, image, "accepted"
                return
            if ws.ledger.exec >= ws.budget:
                ws.stop_reason = "budget_exhausted"
                break
            if rnd >= self.acfg.max_rounds:
                ws.stop_reason = "max_rounds"
                break
            chosen = choose_repair(self.decider, ws, vector, diagnoses)
            action = dataclasses.asdict(chosen)
            parent = image
            image, action = self._execute_action(ws, parent, chosen)
            if not image:
                ws.record_transition(parent, action, error="image_execution_failed")
                ws.stop_reason = "generate_failed"
                break
        best = ws.best_round()
        ws.final_image = best.image if best else ""

    def _execute_action(self, ws, image, chosen):
        from ..core.retry import retry_call
        action = dataclasses.asdict(chosen)
        if chosen.kind == "edit":
            result = self._safe("edit", lambda: retry_call(lambda: self.editor.execute(
                image, ws.constraints, ws.rounds, chosen.constraint_id), stage="edit", attempts=2), None, ws)
            if not result:
                return "", action
            action.update({key: value for key, value in result.items() if key != "image"})
            result = result["image"]
        else:
            action["executed_prompt"] = ws.prompt
            result = self._safe("generate", lambda: retry_call(lambda: self.gen.generate(ws.prompt),
                                stage="generate", attempts=2), "", ws)
        return result, action

    def _diagnose(self, ws, vector):
        return diagnose_vector(self.diagnoser, vector, ws.constraints, ws.transitions,
                               enabled=not self.acfg.get("ablation", {}).get("no_diagnose", False))

    # -------------------------------------------------------------- helpers

    def _verify(self, ws, image):
        return self._safe("verify", lambda: SatisfactionVector.from_verdicts(
            self.verifier.verify(image, ws.constraints)), SatisfactionVector(), ws)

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
        judge_chat = getattr(self.judge, "chat", None)
        if judge_chat is not None and hasattr(judge_chat, "ledger"):
            judge_chat.ledger = ledger

    def save(self, ws, prompt_id, method):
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
            "strategy": self.decider.name if self.mode == "rule" else "model",
            "config": {
                "budget": self.acfg.budget,
                "max_rounds": self.acfg.max_rounds,
                "max_repair": self.acfg.max_repair,
                "llm_diagnose": self.llm_diagnose,
                "local_edit": dict(self.editor.config),
                "ablation": dict(self.acfg.ablation),
            },
            **ws.snapshot(),
            "rounds": rounds,
            "final_local": final_local,
        }
        return save_trajectory(self.outdir, traj, ws.ledger)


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
