import dataclasses
import json
import os
import time

from ..core.errors import classify
from ..core.images import mirror
from ..verifier.vector import SatisfactionVector
from .auditor import UncertaintyAuditor, apply_override
from .diagnosis import LLMDiagnoser, RuleDiagnoser
from .loop import AgentLoop
from .loop_policy import LoopPolicy
from .modules import ParseModule, RepairModule, VerifyDiagnoseModule
from .rewrite import IdentityRewriter, Rewriter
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
        self.gen = gen
        self.judge = judge
        self.chat = chat
        self.outdir = outdir
        self.external_ledger = ledger
        self.mode = str(self.acfg.get("mode", "rule")).lower()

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

    def run(self, prompt, prompt_id="", method="agent", atom_count=None):
        ws = Workspace(prompt, ledger=self.external_ledger)
        ws.atom_count = atom_count
        ws.budget = int(self.acfg.get("budget", 8))
        self._bind_ledger(ws.ledger)
        try:
            self._loop(ws)
        except Exception as e:
            ws.errors.append(str(classify(e, stage="loop")))
            ws.stop_reason = ws.stop_reason or "error"
        self.save(ws, prompt_id, method)
        return ws

    def _loop(self, ws):
        # ① 约束解析（一次 → 冻结）
        ws.constraints = list(self.parse_mod.run(ws.prompt))
        ws.ledger.add_call()
        self.ctx["constraints"] = lambda: ws.constraints
        self.ctx["rounds"] = lambda: list(ws.rounds)
        self.ctx["ledger"] = lambda: ws.ledger

        if not self.acfg.ablation.no_rewrites:
            ws.rewrites = self._safe("rewrite", lambda: self.rewriter.rewrite(ws.prompt), [], ws)
            ws.ledger.add_call()

        image = self._generate_with_retry(ws, ws.best_rewrite() or ws.prompt)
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
            img = self._safe("generate", lambda: self.gen.generate(prompt), "", ws)
            ws.ledger.add_exec()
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
        ws.ledger.add_call()
        if vector.is_empty():
            ws.stop_reason = "verify_failed"
            return

        # 初始生成已经花掉若干次（含失败重试），剩余预算交给模型自己支配
        spent = ws.ledger.exec
        policy = LoopPolicy(action_budget=max(int(self.acfg.budget) - spent, 1))
        policy.best_image = image
        loop.policy = policy
        diagnoses = self._safe("diagnose",
                               lambda: self.verify_mod.diagnose(vector, ws.constraints), [], ws)
        policy.observe(vector.coverage_ratio(), len(vector.blocking()),
                       _count_unlocalizable(diagnoses))
        ws.rounds.append(Round(0, image, vector.to_dicts(), {"kind": "initial"},
                               vector.blocking_ids(), [d.to_dict() for d in diagnoses],
                               "初始生成"))
        if vector.full():
            ws.accepted = True
            ws.stop_reason = "accepted"
            return
        state = _render_state(ws.prompt, ws.constraints, vector, diagnoses,
                              self.acfg.budget, image)

        # 在线判定：每次工具产新图就立刻校验，结果回灌给循环用于进度跟踪
        cache = {"img": image, "vector": vector, "n": 0, "dx": diagnoses}

        def judge_now(img, tool_name="", args=None):
            if img == cache["img"]:
                v = cache["vector"]
                return (v.coverage_ratio(), len(v.blocking()),
                        _count_unlocalizable(cache["dx"]))
            v = self._safe("verify", lambda: self.verify_mod.check(img, ws.constraints),
                           SatisfactionVector(), ws)
            ws.ledger.add_call()
            if v.is_empty():
                v = cache["vector"]
                return (v.coverage_ratio(), len(v.blocking()),
                        _count_unlocalizable(cache["dx"]))
            v = self._maybe_override(ws, img, v)
            cache["img"], cache["vector"] = img, v
            cache["n"] += 1
            d = self._safe("diagnose",
                           lambda: self.verify_mod.diagnose(v, ws.constraints), [], ws)
            cache["dx"] = d
            cov = v.coverage()
            kind = tool_name or "tool"
            if kind == "auto_rollback":
                note = f"检测到退化（{cov}/{len(v)}），已回滚到覆盖率最高的那张"
            else:
                note = f"{kind} → 覆盖率 {cov}/{len(v)}"
            ws.rounds.append(Round(cache["n"], img, v.to_dicts(),
                                   {"kind": kind, "arguments": args or {},
                                    "constraint_id": ""},
                                   v.blocking_ids(), [x.to_dict() for x in d], note))
            ws.final_image = img
            if v.full():
                ws.accepted = True
            return v.coverage_ratio(), len(v.blocking()), _count_unlocalizable(d)

        loop.on_verdict = judge_now
        out = loop.run(ws, state)

        if ws.accepted:
            ws.stop_reason = "accepted"
            return

        # 循环里最后一次判定可能已经被缓存，补一次最终确认
        final_v = cache["vector"]
        if final_v.full():
            ws.accepted = True
            ws.stop_reason = "accepted"
            ws.final_image = cache["img"]
            return

        # 任何非接受终止都交付历史最好那张，绝不交最差的
        best = ws.best_round()
        if best and best.image:
            ws.final_image = best.image
        elif policy.best_image:
            ws.final_image = policy.best_image
        if ws.final_image and ws.final_image != cache["img"]:
            ws.errors.append(
                f"final_rollback: 交付历史最好的图（{ws.final_image[-40:]}），"
                f"而非最后一次尝试的（{cache['img'][-40:]}）")
        ws.stop_reason = out["stop_reason"]

    # ------------------------------------------------- 规则策略（消融）

    def _run_rule_loop(self, ws, image):
        for rnd in range(1, self.acfg.max_rounds + 1):
            vector = self._safe("verify",
                                lambda: self.verify_mod.check(image, ws.constraints),
                                SatisfactionVector(), ws)
            ws.ledger.add_call()
            if vector.is_empty():
                ws.stop_reason = "verify_failed"
                return
            vector = self._maybe_override(ws, image, vector)
            diagnoses = self._safe("diagnose",
                                   lambda: self.verify_mod.diagnose(vector, ws.constraints),
                                   [], ws)
            if self.llm_diagnose and vector.blocking():
                ws.ledger.add_call()

            action = self.repair_mod.run(ws, vector, diagnoses)
            if vector.full() and not self._validate(ws, vector):
                action.kind = "resample"
                action.reason = "全 satisfy 但 final 校验未通过 → 继续重采样"

            ws.rounds.append(Round(rnd, image, vector.to_dicts(), action.__dict__,
                                   vector.blocking_ids(),
                                   [d.to_dict() for d in diagnoses], action.reason))

            if vector.full() and action.kind == "accept":
                ws.accepted = True
                ws.stop_reason = "accepted"
                ws.final_image = image
                return
            # 预算检查放在执行之前，避免多花一次
            if ws.ledger.exec >= self.acfg.budget:
                ws.stop_reason = "budget_exhausted"
                break

            image = self._step(ws, image, action)
            ws.ledger.add_exec()
            if not image:
                ws.stop_reason = "generate_failed"
                break
        else:
            ws.stop_reason = ws.stop_reason or "max_rounds"

        best = ws.best_round()
        ws.final_image = best.image if best else image

    def _step(self, ws, image, action):
        if action.kind == "edit":
            instruction = f"{action.instruction} {PRESERVE}".strip()
            return self._safe("edit", lambda: self.gen.edit(image, instruction), "", ws)
        rewrite = ws.best_rewrite() or ws.prompt
        img = self._safe("generate", lambda: self.gen.generate(rewrite), "", ws)
        ws.record_rewrite(rewrite, ws.geomean_score(ws.rounds[-1]) if ws.rounds else 0.0)
        return img

    # -------------------------------------------------------------- helpers

    def _safe(self, stage, fn, default, ws):
        try:
            return fn()
        except Exception as e:
            ws.errors.append(str(classify(e, stage=stage)))
            return default

    def _maybe_override(self, ws, image, vector):
        """受限存疑覆盖：连续多轮全是 uncertain 时，交给独立复核者裁决。"""
        if self.auditor is None:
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
        ws.ledger.add_call()
        ws.audits.append({"image": image, "flipped": result.flipped,
                          "reason": result.reason})
        return apply_override(vector, result.flipped)

    def _validate(self, ws, vector):
        if not self.validate_final:
            return True
        if not ws.constraints:
            ws.errors.append("validate: 约束集合为空")
            return False
        if len(vector) != len(ws.constraints):
            ws.errors.append(f"validate: 判定条数 {len(vector)} != 约束条数 {len(ws.constraints)}")
            return False
        return vector.full()

    def _bind_ledger(self, ledger):
        if self.chat is not None and hasattr(self.chat, "ledger"):
            self.chat.ledger = ledger

    def save(self, ws, prompt_id, method):
        d = os.path.join(self.outdir, "trajectories")
        os.makedirs(d, exist_ok=True)
        stem = prompt_id or str(int(time.time() * 1000))
        rounds = self._mirror_rounds(ws, stem)
        final_local = ""
        for r in rounds:
            if r["image"] and r["image"] == ws.final_image:
                final_local = r["local"]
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
        with open(os.path.join(d, f"{stem}.json"), "w", encoding="utf-8") as f:
            json.dump(traj, f, ensure_ascii=False)

    def _mirror_rounds(self, ws, stem):
        """每轮的图按「第几轮」编号存进 images/，轨迹里记下相对路径。"""
        out = []
        for r in ws.rounds:
            item = dataclasses.asdict(r)
            item["local"] = mirror(r.image, self.outdir, f"{stem}_r{r.round_no}")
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
            item["下一步"] = ("这条无法通过局部编辑修好——主体本身就不支持该动作/该状态。"
                              "不要再用 edit 改它，换 generate 或考虑 give_up")
        else:
            fixable.append(cid)
            item["下一步"] = "用 edit 按 edit_instruction 改这一条"
        out.append(item)
    return {"逐条": out, "可改": fixable, "不可改": hopeless}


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
        "根因诊断": _diagnosis_view(diagnoses),
        "预算": {"图像执行上限": budget, "已用": 1},
        "说明": ("约束已冻结不可修改。调用工具时必须使用上面「当前图url」里的真实地址，"
                 "不要自己编造 URL。把这张图修到全部满足。"),
    }, ensure_ascii=False)
