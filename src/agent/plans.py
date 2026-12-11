"""Validate execution choices against a frozen goal and a specific verified parent."""
from copy import deepcopy

from ..core.errors import HarnessError
from ..data.constraints import Type
from ..verifier.observation import repair_target
from ..verifier.grounding import complete_inventory, count_repair_plan

OPERATIONS = ["adjust_pose", "adjust_relation", "adjust_count", "clarify_property", "repair_structure"]

STRATEGIES = {"adjust_pose": {"pose", "emphasize"}, "adjust_relation": {"layout", "emphasize"},
              "adjust_count": {"layout", "emphasize"}, "clarify_property": {"pose", "layout", "emphasize"},
              "repair_structure": {"layout", "emphasize"}}

DEFAULT_STRATEGY = {"adjust_pose": "pose", "adjust_relation": "layout", "adjust_count": "layout",
                    "clarify_property": "emphasize", "repair_structure": "layout"}


def strategies(operation, target):
    """Allowed strategies for one operation.

    Property-like attributes (color/material/texture/pattern) are emphasize-only:
    layout/pose would turn a local property change into a whole-image rearrangement.
    Pose/state attributes keep the pose channel.
    """
    if operation == "clarify_property":
        return {"pose", "emphasize"} if getattr(target, "attr_kind", None) in ("pose", "state") else {"emphasize"}
    return STRATEGIES[operation]


def default_strategy(target, plan=None):
    """Strategy used when the caller omits one: follow the target kind, then the plan operation."""
    if target is not None and target.type is Type.ATTRIBUTE:
        return "pose" if target.attr_kind in ("pose", "state") else "emphasize"
    if plan and plan.get("operation") in DEFAULT_STRATEGY:
        return DEFAULT_STRATEGY[plan["operation"]]
    if target is None:
        return "emphasize"
    if target.type in (Type.SPATIAL, Type.COUNT):
        return "layout"
    if target.type is Type.ACTION:
        return "pose"
    return "emphasize"


def legal_strategies(target):
    """Union of strategies allowed by any operation of this target (operation-aware)."""
    if target is None:
        return set()
    out = set()
    for operation in plan_contract(target)["operations"]:
        out |= strategies(operation, target)
    return out


def plan_contract(target):
    operations = {Type.COUNT: {"adjust_count", "repair_structure"}, Type.SPATIAL: {"adjust_relation"},
                  Type.ATTRIBUTE: {"clarify_property"}, Type.ACTION: {"adjust_pose", "adjust_relation"}}[target.type]
    if target.type is Type.ATTRIBUTE and target.attr_kind == "pose":
        operations = operations | {"adjust_pose"}
    if target.type is Type.ACTION and not target.action_object:
        operations = operations - {"adjust_relation"}
    reference = "reference" if target.type is Type.SPATIAL else "object" if target.type is Type.ACTION and target.action_object else None
    return {"constraint_id": target.id, "target_role": "subject",
            "operations": {operation: {"strategies": sorted(strategies(operation, target)),
                            "reference_role": reference if operation == "adjust_relation" else None}
                           for operation in sorted(operations)},
            "scope_modes": ["all", "subset"],
            "evidence_conditions": "subset requires a complete parent inventory; repair_structure requires a reported defect"}


def validate_edit_plan(plan, target, parent, observation, strategy=None):
    if plan is None:
        return None  # Legacy/default strategy path remains available.
    def fail(message, details=None):
        raise HarnessError(message, "invalid_edit_plan", {"allowed_plan": plan_contract(target), **(details or {})})
    if not parent or not parent.verified or not repair_target(observation):
        fail("Plan requires a verified parent and usable repair target")
    if not isinstance(plan, dict) or set(plan) - {"operation", "target_role", "scope", "reference_role"}:
        fail("Unknown plan fields")
    operation, scope = plan.get("operation"), plan.get("scope")
    allowed = plan_contract(target)["operations"]
    if operation not in allowed or plan.get("target_role") != "subject":
        fail("Plan operation/role does not match the frozen target")
    if strategy is not None and strategy not in strategies(operation, target):
        allowed = sorted(strategies(operation, target))
        fail(f"Strategy '{strategy}' is not valid for operation '{operation}'; allowed: {allowed}",
             {"strategy": strategy, "operation": operation, "allowed_strategies": allowed})
    if operation == "repair_structure" and "ambiguous_instance_structure" not in observation.get("issues", []):
        fail("No reported structure defect")
    ref = "reference" if target.type is Type.SPATIAL else "object" if target.type is Type.ACTION and target.action_object else None
    if operation == "adjust_relation":
        if ref is None or plan.get("reference_role") != ref:
            fail("Missing or incorrect relation role")
    elif "reference_role" in plan:
        fail("Reference role is not applicable to this operation")
    if not isinstance(scope, dict) or set(scope) - {"mode", "instance_ids"} or scope.get("mode") not in {"all", "subset"}:
        fail("Invalid plan scope")
    ids = scope.get("instance_ids", [])
    if not isinstance(ids, list) or any(not isinstance(x, str) or not x for x in ids) or len(set(ids)) != len(ids):
        fail("Invalid plan member IDs")
    resolved = deepcopy(plan)
    resolved["scope"]["instance_ids"] = sorted(ids)
    resolved["subject_id"] = target.subject_id
    resolved["frozen_goal"] = target.to_dict()
    if scope["mode"] == "all":
        if ids:
            fail("Whole-group scope must not supply member IDs")
        return resolved
    if not ids:
        fail("Subset requires member IDs")
    inventory = complete_inventory(parent.verdicts, target.subject_id or target.subject)
    if inventory is None:
        fail("Subset requires a unique valid complete inventory on this parent")
    instances = {row["id"]: row for row in inventory["observation"]["instances"]}
    if not set(ids) <= set(instances):
        fail("Unknown or wrong-group plan member")
    if operation == "adjust_count":
        route = count_repair_plan(observation, target)
        if not route or route["operation"] != "remove" or len(ids) != route["difference"] or not set(ids) <= {x["id"] for x in route["candidates"]}:
            fail("Count subset must match the checked removal difference and candidates")
    if operation == "repair_structure":
        fail("Ambiguous structure does not support member selection")
    resolved["inventory_source"] = inventory["constraint_id"]
    resolved["reported_boxes"] = [instances[x]["bbox"] for x in sorted(ids)]
    return resolved
