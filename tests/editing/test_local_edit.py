"""Pixel-level and end-to-end tests without paid APIs or model credentials."""
import base64
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw
import pytest

from src.agent.harness import Harness
from src.core.errors import HarnessError, BudgetExceeded
from src.core.execution import ImageExecutor
from src.core.ledger import Ledger
from src.core.images import save
from src.data.constraints import Constraint, Type
from src.editing.local_editor import load_image, pixel_digest, settings
from src.editing.regions import pixel_box, crop_box, resolve_regions, RegionUnavailable
from src.editing.service import EditService
from src.runstate import Round
from src.verifier.state import State, Verdict
from tests.fakes import FakeParser
from tests.support import make_cfg, ScriptedChat, grounded_count_observation, parsed_verdict, grounded_anchor


def scene(tmp_path):
    image = Image.new("RGB", (160, 120), (30, 40, 50))
    draw = ImageDraw.Draw(image)
    draw.rectangle((48, 36, 79, 71), fill=(210, 20, 20))
    draw.rectangle((112, 24, 135, 47), fill=(20, 200, 20))
    path = tmp_path / "source.png"
    image.save(path)
    c = Constraint("color", Type.ATTRIBUTE, "a blue cow", "cow", {"attr": "color", "value": "blue"}, "e1")
    obs = {"protocol": "grounded-v2", "participants": {"subject": grounded_anchor("e1", [.3, .3, .5, .6])},
           "checks": [{"key": "property", "state": "contradicted", "evidence": "red surface",
                       "basis": ["visible_property"], "anchors": ["subject"]}]}
    v = parsed_verdict(c, obs, "violated").to_dict()
    return str(path), c, v, Round(0, str(path), [v])


class CropBackend:
    def __init__(self, source, directory, behavior="paint"):
        self.source, self.directory, self.behavior = source, Path(directory), behavior
        self.calls = []

    def generate(self, prompt):
        self.calls.append(("generate", prompt))
        return self.source

    def edit(self, image, instruction):
        self.calls.append(("edit", image, instruction))
        if self.behavior == "timeout":
            raise TimeoutError("simulated request failure")
        result = load_image(image)
        # Operate on the known red test object, not on implementation coordinates.
        if self.behavior == "paint":
            pixels = result.load()
            for y in range(result.height):
                for x in range(result.width):
                    if pixels[x, y] == (210, 20, 20):
                        pixels[x, y] = (20, 20, 210)
        elif self.behavior == "context":
            result = Image.new("RGB", result.size, "white")
        elif self.behavior == "aspect":
            result = result.resize((result.width * 2, result.height))
        path = self.directory / f"result-{len(self.calls)}.png"
        result.save(path)
        return str(path)


def editor(tmp_path, behavior="paint", mode="required", budget=3):
    source, c, v, parent = scene(tmp_path)
    backend = CropBackend(source, tmp_path, behavior)
    ledger = Ledger()
    executor = ImageExecutor(backend, ledger, budget)
    service = EditService(executor, tmp_path / "edits", {"mode": mode})
    return service, backend, ledger, source, c, v, parent


@pytest.mark.parametrize("config,requested", [("off", "local"), ("required", "whole")])
def test_explicit_route_cannot_bypass_configuration(tmp_path, config, requested):
    service, backend, ledger, source, c, _, parent = editor(tmp_path, mode=config)
    with pytest.raises(Exception, match="conflicts with"):
        service.execute(source, [c], [parent], c.id, edit_mode=requested)
    assert not backend.calls and ledger.exec == 0


@pytest.mark.parametrize("requested,expected", [("local", "crop_composite"), ("whole", "whole_image")])
def test_explicit_route_executes_once_and_records_choice(tmp_path, requested, expected):
    service, backend, ledger, source, c, _, parent = editor(tmp_path, mode="auto")
    result = service.execute(source, [c], [parent], c.id, edit_mode=requested)
    assert result["local_edit"]["mode"] == expected
    assert result["local_edit"]["requested_mode"] == requested
    assert ledger.exec == 1 and len(backend.calls) == 1


def test_explicit_local_never_falls_back_for_unsupported_target(tmp_path):
    service, backend, ledger, source, _, _, parent = editor(tmp_path, mode="auto")
    c = Constraint("relation", Type.SPATIAL, "cow behind tree", "cow",
                   {"relation": "behind", "reference": "tree"}, "e1")
    with pytest.raises(HarnessError) as error:
        service.execute(source, [c], [parent], c.id, edit_mode="local")
    assert error.value.code == "local_region_unavailable"
    assert not backend.calls and ledger.exec == 0


def test_composite_changes_target_and_preserves_every_outside_pixel(tmp_path):
    service, backend, ledger, source, c, _, parent = editor(tmp_path)
    result = service.execute(source, [c], [parent], c.id)
    before, after = load_image(source), load_image(result["image"])
    assert after.size == before.size and before.getpixel((60, 50)) != after.getpixel((60, 50))
    mask = load_image(result["local_edit"]["artifacts"]["support"]).convert("L")
    delta = ImageChops.difference(before, after)
    outside = Image.composite(delta, Image.new("RGB", before.size), ImageChops.invert(mask))
    assert outside.getbbox() is None
    assert after.getpixel((120, 30)) == before.getpixel((120, 30))
    assert ledger.exec == len(backend.calls) == 1
    receipt = json.loads(Path(result["local_edit"]["receipt"]).read_text(encoding="utf-8"))
    assert receipt["outside_changed_pixels"] == 0
    assert receipt["parent_pixel_sha256"] == pixel_digest(before)
    assert receipt["status"] == "composited_pending_semantic_verification"
    assert "context crop" in result["executed_instruction"]
    assert "full scene" in result["executed_instruction"]
    assert save(result["image"], str(tmp_path / "final"), "copy").endswith(".png")


def test_resume_replays_saved_local_request_and_keeps_original_receipt(tmp_path):
    service, backend, ledger, source, c, v, parent = editor(tmp_path, "timeout")
    with pytest.raises(TimeoutError):
        service.execute(source, [c], [parent], c.id)
    manifest = next((tmp_path / "edits").glob("*/receipt.json"))
    original = manifest.read_bytes()
    backend.behavior = "paint"
    result = service.local.resume_edit(manifest, c, parent, v)
    assert ledger.exec == len(backend.calls) == 2
    assert backend.calls[0][2] == backend.calls[1][2]
    assert pixel_digest(load_image(backend.calls[0][1])) == pixel_digest(load_image(backend.calls[1][1]))
    assert manifest.read_bytes() == original
    assert result["local_edit"]["outside_changed_pixels"] == 0
    assert load_image(result["image"]).getpixel((60, 50)) != load_image(source).getpixel((60, 50))


@pytest.mark.parametrize("artifact", ["parent", "context", "mask"])
def test_resume_refuses_changed_local_artifacts_before_paid_call(tmp_path, artifact):
    service, backend, ledger, source, c, v, parent = editor(tmp_path, "timeout")
    with pytest.raises(TimeoutError):
        service.execute(source, [c], [parent], c.id)
    manifest = next((tmp_path / "edits").glob("*/receipt.json"))
    receipt = json.loads(manifest.read_text(encoding="utf-8"))
    path = receipt["artifacts"][artifact]
    with Image.open(path) as saved:
        changed = saved.copy()
    changed.putpixel((0, 0), 123 if changed.mode == "L" else (123, 123, 123))
    changed.save(path)
    with pytest.raises(HarnessError) as error:
        service.local.resume_edit(manifest, c, parent, v)
    assert error.value.code == "invalid_resume"
    assert ledger.exec == len(backend.calls) == 1


@pytest.mark.parametrize("behavior,code", [("aspect", "local_geometry_changed"),
    ("context", "local_context_changed"), ("unchanged", "local_no_change")])
def test_paid_bad_candidates_are_rejected_without_whole_image_fallback(tmp_path, behavior, code):
    service, backend, ledger, source, c, _, parent = editor(tmp_path, behavior, "auto")
    with pytest.raises(HarnessError) as error:
        service.execute(source, [c], [parent], c.id)
    assert error.value.code == code
    assert ledger.exec == len(backend.calls) == 1
    assert ledger.events[-1]["event"] == "local_edit_rejected"
    receipt = json.loads(next((tmp_path / "edits").glob("*/receipt.json")).read_text(encoding="utf-8"))
    assert receipt["status"] == "rejected" and receipt["error_code"] == code


def test_failed_requests_and_exhaustion_are_counted_once(tmp_path):
    service, backend, ledger, source, c, _, parent = editor(tmp_path, "timeout", budget=1)
    with pytest.raises(TimeoutError):
        service.execute(source, [c], [parent], c.id)
    with pytest.raises(BudgetExceeded):
        service.execute(source, [c], [parent], c.id)
    assert ledger.exec == len(backend.calls) == 1


@pytest.mark.parametrize("mode", ["auto", "required", "off"])
def test_relation_edit_has_explicit_route_and_never_uses_small_crop(tmp_path, mode):
    service, backend, ledger, source, _, _, parent = editor(tmp_path, mode=mode)
    c = Constraint("relation", Type.SPATIAL, "cow left of bird", "cow", {"relation": "left", "reference": "bird"})
    if mode == "required":
        with pytest.raises(RegionUnavailable):
            service.execute(source, [c], [parent], c.id)
        assert ledger.exec == 0
    else:
        result = service.execute(source, [c], [parent], c.id)
        assert result["local_edit"]["mode"] == "whole_image"
        assert result["local_edit"]["fallback_reason"]
        assert backend.calls[0][1] == source and ledger.exec == 1


def test_coordinate_transform_edges_and_invalid_boxes():
    assert pixel_box([.101, .2, .399, .8], (101, 80)) == (10, 16, 41, 64)
    assert crop_box((10, 16, 41, 64), (0, 0, 101, 80)) == [10/101, .2, 41/101, .8]
    for box in ([0, 0, 0, 1], [0, 0, 1.1, 1], [0, 0, float("nan"), 1]):
        with pytest.raises(RegionUnavailable):
            pixel_box(box, (100, 100))
    with pytest.raises(RegionUnavailable):
        crop_box((0, 0, 10, 10), (1, 1, 20, 20))


def test_stale_parent_and_overlapping_protected_object_rejected(tmp_path):
    source, c, v, parent = scene(tmp_path)
    with pytest.raises(RegionUnavailable, match="stale"):
        resolve_regions("another.png", parent, c, v, None, (160, 120))
    other = deepcopy(v)
    other["constraint_id"] = "bird"
    other["observation"]["participants"]["subject"] = grounded_anchor("e2", [.4, .4, .6, .7])
    parent.verdicts.append(other)
    with pytest.raises(RegionUnavailable, match="overlaps"):
        resolve_regions(source, parent, c, v, None, (160, 120))


def test_remove_route_resolves_exactly_excess_instances_and_protects_rest(tmp_path):
    service, _, _, source, _, _, _ = editor(tmp_path)
    c = Constraint("count", Type.COUNT, "two cows", "cow", {"mode": "exact", "n": 2}, "e1")
    v = parsed_verdict(c, grounded_count_observation(c, 3), "violated").to_dict()
    parent = Round(0, source, [v])
    # Observe the resolved plan without requesting a synthetic removal from a color backend.
    captured = {}
    def run(image, target, selected_parent, observation, plan, requested_mode="auto"):
        captured.update(plan)
        region = resolve_regions(image, selected_parent, target, observation, plan, (160, 120))
        assert len(region.editable) == 1 and len(region.protected) == 2
        return {"image": source, "local_edit": {}}
    service.local.edit = run
    service.execute(source, [c], [parent], c.id)
    assert captured["scope"]["mode"] == "subset" and len(captured["scope"]["instance_ids"]) == 1


def test_local_config_validation():
    for cfg in ({"mode": "guess"}, {"padding": float("nan")}, {"max_mask_fraction": 1.1},
                {"feather_pixels": True}, {"aspect_tolerance": 0}, {"unknown": 1}):
        with pytest.raises(ValueError):
            settings(cfg)


@pytest.mark.parametrize("mode", ["rule", "loop"])
@pytest.mark.parametrize("semantic_success", [True, False])
def test_both_policies_verify_full_composite_and_save_receipt(tmp_path, mode, semantic_success):
    source, c, initial, _ = scene(tmp_path)
    gen = CropBackend(source, tmp_path)
    class Judge:
        def __init__(self):
            self.images = []
        def verify(self, image, constraints):
            self.images.append(image)
            assert list(constraints) == [c]
            value = Verdict.from_dict(deepcopy(initial))
            if len(self.images) > 1 and semantic_success:
                assert Path(image).name == "composite.png"
                value.state, value.score = State.SAT, 1.0
            return [value]
    judge = Judge()
    chat = ScriptedChat([{"tool_calls": [{"name": "edit", "arguments": {
        "image": source, "constraint_id": c.id, "edit_mode": "local"}}]}]) if mode == "loop" else None
    cfg = make_cfg(mode=mode, budget=2, local_edit={"mode": "required"})
    ws = Harness(gen, judge, FakeParser([c]), chat, cfg, str(tmp_path / mode)).run("blue cow", "local")
    assert ws.ledger.exec == 2 and len(gen.calls) == 2 and len(judge.images) == 2
    assert ws.accepted is semantic_success
    if mode == "loop":
        payload = json.loads(chat.seen[0])
        hint = payload["编辑路线"][0]
        assert hint["local_status"] == "needs_parent_geometry_check"
        assert hint["allowed_edit_modes"] == ["local"]
        assert ws.rounds[-1].action["local_edit"]["requested_mode"] == "local"
    assert ws.rounds[-1].action["local_edit"]["outside_changed_pixels"] == 0
    saved = json.loads((tmp_path / mode / "trajectories" / "local.json").read_text(encoding="utf-8"))
    assert saved["final_local"] and saved["rounds"][-1]["action"]["local_edit"]["receipt"]


def test_local_file_encoded_at_backend_and_vision_boundaries(tmp_path):
    from src.gen.adapters.seedream import SeedreamGenerator
    from src.gen.adapters.qwenimage import QwenImageGenerator
    from src.core.llm import Chat
    source, *_ = scene(tmp_path)
    seed = object.__new__(SeedreamGenerator)
    seed.model, seed.size = "test", "2k"
    seed._call = lambda payload: payload
    assert seed.edit(source, "blue")["image"].startswith("data:image/png;base64,")
    qwen = object.__new__(QwenImageGenerator)
    qwen._call = lambda content: content
    assert qwen.edit(source, "blue")[0]["image"].startswith("data:image/png;base64,")
    chat = Chat("http://test", "fake", "test")
    captured = []
    chat.complete = lambda messages, json_mode=False: (captured.append(messages) or "{}", {})
    chat.vision_json("check", source)
    ref = captured[0][0]["content"][1]["image_url"]["url"]
    assert ref.startswith("data:image/png;base64,")
    assert Image.open(BytesIO(base64.b64decode(ref.split(",", 1)[1]))).size == (160, 120)


def test_remove_completes_boundary_without_touching_remaining_instances(tmp_path):
    c = Constraint("count", Type.COUNT, "two cows", "cow", {"mode": "exact", "n": 2}, "e1")
    observation = grounded_count_observation(c, 3)
    before = Image.new("RGB", (160, 120), (30, 40, 50))
    boxes = [pixel_box(row["bbox"], before.size) for row in observation["instances"]]
    for x, y, r, b in boxes:
        ImageDraw.Draw(before).rectangle((x, y, r-1, b-1), fill="red")
    source = str(tmp_path / "three.png")
    before.save(source)
    v = parsed_verdict(c, observation, "violated").to_dict()
    class RemoveBackend:
        def edit(self, image, instruction):
            crop = load_image(image)
            pixels = crop.load()
            for y in range(crop.height):
                for x in range(crop.width):
                    if pixels[x, y] == (255, 0, 0):
                        pixels[x, y] = (30, 40, 50)
            result = tmp_path / "removed.png"
            crop.save(result)
            assert "Remove exactly 1" in instruction
            return str(result)
    service = EditService(ImageExecutor(RemoveBackend(), Ledger(), 1), tmp_path / "edits", {"mode": "required"})
    result = service.execute(source, [c], [Round(0, source, [v])], c.id)
    after = load_image(result["image"])
    removed = after.crop(boxes[0])
    assert removed.getextrema() == ((30, 30), (40, 40), (50, 50))
    for box in boxes[1:]:
        assert after.crop(box).tobytes() == before.crop(box).tobytes()
    assert result["local_edit"]["effective_feather_pixels"] == 0


def test_loop_transient_retry_counts_each_actual_image_attempt(tmp_path, monkeypatch):
    monkeypatch.setattr("src.agent.loop.RETRY_BACKOFF", 0)
    source, c, initial, _ = scene(tmp_path)
    class FlakyBackend(CropBackend):
        def edit(self, image, instruction):
            self.behavior = "paint" if any(call[0] == "edit" for call in self.calls) else "timeout"
            return super().edit(image, instruction)
    class Judge:
        def verify(self, image, constraints):
            value = Verdict.from_dict(deepcopy(initial))
            if image != source:
                value.state, value.score = State.SAT, 1.0
            return [value]
    backend = FlakyBackend(source, tmp_path)
    chat = ScriptedChat([{"tool_calls": [{"name": "edit", "arguments": {"image": source, "constraint_id": c.id}}]}])
    cfg = make_cfg(mode="loop", budget=3, local_edit={"mode": "required"})
    ws = Harness(backend, Judge(), FakeParser([c]), chat, cfg, str(tmp_path / "run")).run("blue cow", "retry")
    assert ws.accepted and ws.ledger.exec == len(backend.calls) == 3
    receipts = [json.loads(p.read_text(encoding="utf-8")) for p in (tmp_path / "run" / "local_edits").glob("*/receipt.json")]
    assert sorted(r["status"] for r in receipts) == ["composited_pending_semantic_verification", "rejected"]


@pytest.mark.parametrize("mode", ["rule", "loop"])
def test_semantic_regression_is_recorded_and_best_parent_delivered(tmp_path, mode):
    source, target, initial, _ = scene(tmp_path)
    extras = [Constraint("material", Type.ATTRIBUTE, "stone cow", "cow", {"attr": "material", "value": "stone"}, "e1"),
              Constraint("pattern", Type.ATTRIBUTE, "striped cow", "cow", {"attr": "pattern", "value": "striped"}, "e1")]
    constraints = [target, *extras]
    class Judge:
        def verify(self, image, requested):
            assert list(requested) == constraints
            result = []
            for c in constraints:
                satisfied = (c == target) == (image != source)
                obs = deepcopy(initial["observation"])
                obs["checks"][0].update(state="supported" if satisfied else "contradicted",
                                        evidence="visible required property" if satisfied else "visible wrong property")
                result.append(parsed_verdict(c, obs, "satisfied" if satisfied else "violated"))
            return result
    chat = ScriptedChat([{"tool_calls": [{"name": "edit", "arguments": {"image": source, "constraint_id": target.id}}]}]) if mode == "loop" else None
    cfg = make_cfg(mode=mode, budget=2, local_edit={"mode": "required"})
    ws = Harness(CropBackend(source, tmp_path), Judge(), FakeParser(constraints), chat, cfg, str(tmp_path / mode)).run("blue stone striped cow", "regression")
    assert not ws.accepted and len(ws.rounds) == 2
    assert ws.final_image == source
    assert ws.rounds[-1].regressed == ["material", "pattern"]
    assert ws.transitions[-1]["regressed"] == ["material", "pattern"]
    if mode == "loop":
        assert any(e["event"] == "image_restored" and e["image"] == source for e in ws.ledger.events)


@pytest.mark.parametrize("limit,reason", [({"max_mask_fraction": .01}, "editable_area_too_large"),
                                         ({"min_context_fraction": .9}, "insufficient_preserved_context")])
def test_ineligible_crop_rejects_before_paid_request(tmp_path, limit, reason):
    service, backend, ledger, source, c, _, parent = editor(tmp_path)
    service.local.config.update(limit)
    with pytest.raises(RegionUnavailable, match=reason):
        service.execute(source, [c], [parent], c.id)
    assert ledger.exec == 0 and not backend.calls


def test_local_route_skips_whole_scene_rendering_but_validates_input(tmp_path, monkeypatch):
    service, backend, ledger, source, c, _, parent = editor(tmp_path)
    def forbidden(*args, **kwargs):
        raise AssertionError("Local execution must not build an unused whole-scene instruction")
    monkeypatch.setattr("src.editing.service.grounded_edit", forbidden)
    with pytest.raises(HarnessError, match="Invalid structured edit details"):
        service.execute(source, [c], [parent], c.id, details={"unrestricted_prompt": "change everything"})
    conflicting = Constraint("other", Type.ATTRIBUTE, "blue bird", "bird", {"attr": "color", "value": "blue"}, "e1")
    with pytest.raises(HarnessError) as error:
        service.execute(source, [c, conflicting], [parent], c.id)
    assert error.value.code == "invalid_entity_binding" and ledger.exec == 0
    result = service.execute(source, [c], [parent], c.id)
    assert result["local_edit"]["mode"] == "crop_composite" and len(backend.calls) == 1


@pytest.mark.parametrize("defect", ["duplicate", "shared", "partial", "wrong_entity", "invalid"])
def test_plan_and_pixel_region_resolution_require_same_complete_inventory(tmp_path, defect):
    from src.agent.plans import validate_edit_plan
    source, _, _, _ = scene(tmp_path)
    c = Constraint("count", Type.COUNT, "two cows", "cow", {"mode": "exact", "n": 2}, "e1")
    observed = parsed_verdict(c, grounded_count_observation(c, 3), "violated").to_dict()
    inventory = deepcopy(observed)
    if defect == "shared":
        inventory["observation"]["shared_from"] = "elsewhere"
    elif defect == "partial":
        inventory["observation"]["scope"] = "witness"
    elif defect == "wrong_entity":
        inventory["observation"]["entity"] = "e2"
    elif defect == "invalid":
        inventory["observation_status"] = "invalid"
    parent = Round(0, source, [inventory] * (2 if defect == "duplicate" else 1))
    plan = {"operation": "adjust_count", "target_role": "subject",
            "scope": {"mode": "subset", "instance_ids": [observed["observation"]["instances"][0]["id"]]}}
    with pytest.raises(HarnessError) as error:
        validate_edit_plan(plan, c, parent, observed, "layout")
    assert error.value.code == "invalid_edit_plan"
    with pytest.raises(RegionUnavailable):
        resolve_regions(source, parent, c, observed, plan, (160, 120))
