"""Route contracts without network calls or speculative coordinate conversion."""
from ..core.errors import HarnessError
from ..data.constraints import Type


def requested_route(config_mode, edit_mode="auto"):
    if edit_mode not in {"auto", "local", "whole"}:
        raise HarnessError("edit_mode must be auto, local or whole", "invalid_edit_mode")
    allowed = {"off": {"auto", "whole"}, "auto": {"auto", "local", "whole"},
               "required": {"auto", "local"}}[config_mode]
    if edit_mode not in allowed:
        raise HarnessError(f"edit_mode={edit_mode} conflicts with local_edit.mode={config_mode}",
                           "edit_route_not_allowed", {"allowed_edit_modes": sorted(allowed)})
    return "whole" if config_mode == "off" else "local" if config_mode == "required" else edit_mode


def route_hint(target, config_mode):
    """Family eligibility is only a hint; geometry is checked on the chosen parent."""
    supported = target.type is Type.COUNT or (target.type is Type.ATTRIBUTE and
                 target.attr_kind in {"color", "material", "texture", "pattern"})
    modes = ["whole"] if config_mode != "required" else []
    if supported and config_mode != "off":
        modes.append("local")
    return {"constraint_id": target.id, "allowed_edit_modes": modes,
            "local_status": "needs_parent_geometry_check" if supported and config_mode != "off" else "unavailable",
            "reason": ("Requires reliable parent boxes, nonoverlap and bounded edit area; count supports removal only"
                       if supported else "Relation, pose, structure and additions need a larger plan"),
            "config_mode": config_mode}
