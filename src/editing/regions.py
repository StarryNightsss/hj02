"""Resolve current-parent observations into conservative pixel regions.

Boxes are model-reported rectangles, not segmentation or proof of identity.
Spatial moves, additions and pose changes need destination/shape planning and
are deliberately excluded from this first bounded executor.
"""
from dataclasses import dataclass
import math

from ..core.errors import HarnessError
from ..data.constraints import Type
from ..verifier.evidence import usable_observation
from ..verifier.grounding import valid_box, count_repair_plan


class RegionUnavailable(HarnessError):
    def __init__(self, reason):
        super().__init__(reason, "local_region_unavailable")


def pixel_box(box, size):
    if not valid_box(box):
        raise RegionUnavailable("invalid_normalized_box")
    w, h = size
    return (max(0, math.floor(box[0] * w)), max(0, math.floor(box[1] * h)),
            min(w, math.ceil(box[2] * w)), min(h, math.ceil(box[3] * h)))


def crop_box(box, roi):
    """Pixel XYXY on the full image -> normalized XYXY in a context crop."""
    x, y, right, bottom = roi
    w, h = right - x, bottom - y
    if w <= 0 or h <= 0 or not (x <= box[0] < box[2] <= right and y <= box[1] < box[3] <= bottom):
        raise RegionUnavailable("box_outside_context")
    return [(box[0] - x) / w, (box[1] - y) / h, (box[2] - x) / w, (box[3] - y) / h]


def inventory(parent, entity):
    rows = [v for v in parent.verdicts if usable_observation(v)
            and v.get("observation", {}).get("entity") == entity
            and v["observation"].get("mode") == "exact"
            and v["observation"].get("scope") == "complete"
            and not v["observation"].get("shared_from")]
    return rows[0] if len(rows) == 1 else None


@dataclass(frozen=True)
class Regions:
    context: tuple
    editable: tuple
    protected: tuple
    instance_ids: tuple
    operation: str

    def to_dict(self):
        return {"context_xyxy": list(self.context), "editable_xyxy": [list(b) for b in self.editable],
                "protected_xyxy": [list(b) for b in self.protected], "instance_ids": list(self.instance_ids),
                "operation": self.operation, "mask_source": "validated_reported_rectangles",
                "crop_boxes": [crop_box(b, self.context) for b in self.editable]}


def resolve_regions(image, parent, target, observed, plan, size, padding=.25):
    if not parent or not parent.verified or parent.image != image:
        raise RegionUnavailable("missing_or_stale_parent")
    if not observed or not usable_observation(observed):
        raise RegionUnavailable("unusable_target_observation")
    entity = target.subject_id or target.subject
    inv = inventory(parent, entity)
    rows = (inv or {}).get("observation", {}).get("instances", [])
    ids = list((plan or {}).get("scope", {}).get("instance_ids", []))
    selected = [row for row in rows if row["id"] in ids] if ids else rows
    operation = (plan or {}).get("operation")
    if target.type is Type.ATTRIBUTE and target.attr_kind in {"color", "material", "texture", "pattern"}:
        if operation not in (None, "clarify_property"):
            raise RegionUnavailable("operation_changes_shape_or_position")
        operation = "clarify_property"
        boxes = [row["bbox"] for row in selected]
        if not boxes and not ids:
            anchor = observed.get("observation", {}).get("participants", {}).get("subject", {})
            if anchor.get("entity") == entity and valid_box(anchor.get("bbox")):
                boxes = [anchor["bbox"]]
    elif target.type is Type.COUNT:
        route = count_repair_plan(observed, target)
        if not route or route["operation"] != "remove" or not route["localizable"]:
            raise RegionUnavailable("count_requires_addition_or_ambiguous_removal")
        if not ids or len(ids) != route["difference"] or not inv:
            raise RegionUnavailable("removal_requires_explicit_checked_members")
        operation = "remove_instances"
        boxes = [row["bbox"] for row in selected]
    else:
        raise RegionUnavailable("relation_pose_or_structure_requires_larger_plan")
    if not boxes or (ids and len(selected) != len(ids)):
        raise RegionUnavailable("missing_target_boxes")
    editable = tuple(pixel_box(b, size) for b in boxes)
    protected = set()
    # Remaining members of the same group must not be changed by a subset edit.
    if ids:
        protected.update(pixel_box(row["bbox"], size) for row in rows if row["id"] not in ids)
    for verdict in parent.verdicts:
        if not usable_observation(verdict):
            continue
        obs = verdict.get("observation", {})
        anchors = list(obs.get("participants", {}).values())
        if obs.get("entity") != entity:
            anchors += obs.get("instances", []) + obs.get("witnesses", [])
        for anchor in anchors:
            if anchor.get("entity", obs.get("entity")) != entity and valid_box(anchor.get("bbox")):
                protected.add(pixel_box(anchor["bbox"], size))
    # Do not cut a target in half just to protect an overlapping rectangle.
    for a in editable:
        for b in protected:
            if min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1]):
                raise RegionUnavailable("target_overlaps_protected_object")
    left, top = min(b[0] for b in editable), min(b[1] for b in editable)
    right, bottom = max(b[2] for b in editable), max(b[3] for b in editable)
    dx, dy = max(8, math.ceil((right - left) * padding)), max(8, math.ceil((bottom - top) * padding))
    roi = (max(0, left - dx), max(0, top - dy), min(size[0], right + dx), min(size[1], bottom + dy))
    return Regions(roi, editable, tuple(sorted(protected)), tuple(ids), operation)
