"""One checked editing path for model-driven and rule-driven repair."""
from ..agent.instructions import grounded_edit, source_verdict, validate_edit_request
from ..agent.plans import default_strategy, validate_edit_plan
from ..core.errors import HarnessError
from ..data.constraints import Type
from ..verifier.grounding import count_repair_plan
from .local_editor import LocalEditor, settings
from .regions import RegionUnavailable
from .routing import requested_route


class EditService:
    def __init__(self, executor, directory="", config=None):
        self.executor = executor
        self.config = settings(config)
        self.local = LocalEditor(executor, directory, self.config)

    def execute(self, image, constraints, rounds, constraint_id, strategy=None, details=None, plan=None, edit_mode="auto"):
        route_mode = requested_route(self.config["mode"], edit_mode)
        target = next((c for c in constraints if c.id == constraint_id), None)
        if target is None:
            raise HarnessError("Unknown edit target", "invalid_constraint")
        if strategy is None:
            strategy = default_strategy(target, plan)
        observed = source_verdict(rounds, image, constraint_id)
        parent = next((r for r in reversed(rounds) if r.image == image and r.verified), None)
        validated = validate_edit_plan(plan, target, parent, observed, strategy)
        fallback = "disabled"
        if route_mode != "whole":
            validate_edit_request(target, constraints, strategy, details)
            try:
                local_plan = validated
                # Deterministic removal selects exactly the checked count difference.
                if target.type is Type.COUNT and plan is None:
                    route = count_repair_plan(observed, target) if observed else None
                    if route and route["operation"] == "remove" and route["localizable"]:
                        selected = sorted(route["candidates"], key=lambda row: row["id"])[:route["difference"]]
                        local_plan = validate_edit_plan({"operation": "adjust_count", "target_role": "subject",
                            "scope": {"mode": "subset", "instance_ids": [row["id"] for row in selected]}},
                            target, parent, observed, "layout")
                # Unsupported families can fall back without downloading a source.
                if not (target.type is Type.COUNT or (target.type is Type.ATTRIBUTE and
                        target.attr_kind in {"color", "material", "texture", "pattern"})):
                    raise RegionUnavailable("relation_pose_or_structure_requires_larger_plan")
                if not parent or not observed:
                    raise RegionUnavailable("missing_verified_parent_observation")
                result = self.local.edit(image, target, parent, observed, local_plan, requested_mode=edit_mode)
                result["local_edit"].update(requested_mode=edit_mode, executed_mode="local")
                return {**result, "constraint_id": constraint_id, "validated_plan": local_plan,
                        "plan_source": "validated" if local_plan else "legacy_strategy", "plan_adjustments": []}
            except RegionUnavailable as exc:
                if route_mode == "local":
                    exc.details = {"requested_mode": edit_mode,
                        "image_attempted": False, "allowed_edit_modes": ["whole"] if self.config["mode"] == "auto" else [],
                        "next_step": "Choose another eligible target, whole if allowed, or stop; do not invent boxes"}
                    raise
                fallback = str(exc)
        # Only pre-execution region eligibility permits fallback. Never mask a
        # failed paid attempt with an additional unreported whole-image edit.
        actual = grounded_edit(target, constraints, strategy, details, observation=observed, validated_plan=validated)
        ledger = getattr(self.executor, "ledger", None)
        receipt = {"mode": "whole_image", "fallback_reason": "explicit_whole" if edit_mode == "whole" else fallback,
                   "requested_mode": edit_mode, "executed_mode": "whole"}
        if ledger is not None:
            ledger.record("edit_route", constraint_id=constraint_id, **receipt)
        url = self.executor.edit(image, actual)
        return {"image": url, "constraint_id": constraint_id, "executed_instruction": actual,
                "validated_plan": validated, "plan_adjustments": [],
                "plan_source": "validated" if validated else "legacy_strategy", "local_edit": receipt}
