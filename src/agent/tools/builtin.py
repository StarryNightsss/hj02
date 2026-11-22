"""六个工具的执行体。

除记账外不做别的判断——预算检查与拒绝都在 LoopPolicy 里，
这里只做「拿到参数 → 调后端 → 记账 → 返回结构化结果」。
"""

from .base import ARR, INT, STR, Tool, schema
from ..instructions import grounded_edit, source_verdict, DETAILS
from ...core.errors import HarnessError
from ...core.execution import ImageExecutor
from ..plans import validate_edit_plan, OPERATIONS


def build_tools(ctx):
    """ctx 需要提供：gen / judge / constraints / rounds / ledger 访问器。

    返回 {name: Tool}，模型的工具菜单与执行共用同一份定义。
    """
    gen, judge = ctx["gen"], ctx["judge"]

    def _call():
        led = ctx.get("ledger", lambda: None)()
        if led is not None and not getattr(getattr(judge, "chat", None), "records_calls", False):
            led.add_call()

    def generate(prompt):
        # 再生成仍基于固定原始要求，模型提出的 prompt 只作为历史记录。
        actual = ctx.get("prompt", lambda: prompt)()
        url = gen.generate(actual)
        return {"image": url, "executed_prompt": actual}

    def edit(image, constraint_id, strategy="pose", instruction=None, details=None, plan=None):
        constraints = ctx["constraints"]()
        target = next((c for c in constraints if c.id == constraint_id), None)
        if target is None:
            raise HarnessError("目标约束不存在", "invalid_constraint")
        observed = source_verdict(ctx.get("rounds", lambda: ())(), image, constraint_id)
        parent = next((r for r in reversed(ctx.get("rounds", lambda: ())()) if r.image == image and r.verified), None)
        validated = validate_edit_plan(plan, target, parent, observed, strategy)
        actual = grounded_edit(target, constraints, strategy, details, observation=observed, validated_plan=validated)
        url = gen.edit(image, actual)
        return {"image": url, "constraint_id": constraint_id,
                "executed_instruction": actual, "validated_plan": validated,
                "plan_adjustments": [], "plan_source": "validated" if validated else "legacy_strategy"}

    def inspect(image, constraint_ids):
        """只判指定约束——用于确认某个失败是否真的还在。"""
        wanted = [c for c in ctx["constraints"]() if c.id in set(constraint_ids)]
        if not wanted:
            raise ValueError(f"没有匹配的约束: {constraint_ids}")
        verdicts = judge.verify(image, wanted)
        _call()
        return {"verdicts": [v.to_dict() for v in verdicts]}

    def compare(image_a, image_b, constraint_ids=None):
        """判两张图，给出各自覆盖数与平均分，供模型判断哪张更好。"""
        cons = ctx["constraints"]()
        if constraint_ids:
            keep = set(constraint_ids)
            cons = [c for c in cons if c.id in keep]
        va, vb = judge.verify(image_a, cons), judge.verify(image_b, cons)
        _call()
        _call()
        return {
            "a": _summary(va),
            "b": _summary(vb),
            "better": "a" if _score(va) >= _score(vb) else "b",
        }

    def rollback(round_no):
        """回到历史某一轮，在其图像上继续。"""
        for r in ctx["rounds"]():
            if r.round_no == int(round_no):
                return {"image": r.image, "round_no": r.round_no, "rollback_to": int(round_no)}
        raise ValueError(f"没有第 {round_no} 轮")

    def give_up(reason):
        """主动终止，返回当前 best-partial。"""
        return {"accepted": False, "reason": reason, "stop": True}

    return {
        "generate": Tool("generate", "用提示文本生成一张全新的图", 
                         schema({"prompt": STR}, ["prompt"]),
                         read_only=False, costly=True, execute=generate,
                         image_executor=gen if isinstance(gen, ImageExecutor) else None),
        "edit": Tool("edit", "按冻结约束生成编辑指令；instruction 仅记录建议，不直接执行",
                     schema({"image": STR, "constraint_id": STR, "instruction": STR,
                             "strategy": {"type": "string", "enum": ["pose", "layout", "emphasize"]},
                             "details": schema({k: {"type": "string", "enum": list(v)} for k, v in DETAILS.items()}),
                             "plan": schema({"operation": {"type": "string", "enum": OPERATIONS},
                                             "target_role": {"type": "string", "enum": ["subject"]},
                                             "reference_role": {"type": "string", "enum": ["object", "reference"]},
                                             "scope": schema({"mode": {"type": "string", "enum": ["all", "subset"]},
                                                              "instance_ids": ARR}, ["mode"])},
                                            ["operation", "target_role", "scope"])},
                            ["image", "constraint_id"]),
                     read_only=False, costly=True, execute=edit,
                     image_executor=gen if isinstance(gen, ImageExecutor) else None),
        "inspect": Tool("inspect", "只对指定约束重新判定，用于确认失败是否仍在",
                        schema({"image": STR, "constraint_ids": ARR}, ["image", "constraint_ids"]),
                        read_only=True, costly=False, execute=inspect),
        "compare": Tool("compare", "对比两张图，给出哪张更接近全部约束",
                        schema({"image_a": STR, "image_b": STR, "constraint_ids": ARR},
                               ["image_a", "image_b"]),
                        read_only=True, costly=False, execute=compare),
        "rollback": Tool("rollback", "回到历史某一轮的图像，在其基础上继续修复",
                         schema({"round_no": INT}, ["round_no"]),
                         read_only=True, costly=False, execute=rollback),
        "give_up": Tool("give_up", "停止修复，返回历史中最好的一张；必须说明理由",
                        schema({"reason": STR}, ["reason"]),
                        read_only=True, costly=False, execute=give_up),
    }


def _score(verdicts):
    n = max(len(verdicts), 1)
    return sum(1 for v in verdicts if v.state.value == "satisfied") / n


def _summary(verdicts):
    return {
        "coverage": sum(1 for v in verdicts if v.state.value == "satisfied"),
        "total": len(verdicts),
        "blocking": [v.constraint_id for v in verdicts if v.state.value != "satisfied"],
        "mean_score": round(sum(v.score for v in verdicts) / max(len(verdicts), 1), 3),
    }
