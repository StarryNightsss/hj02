"""Crop editing with a bounded composite; no implicit mask API support.

The context-drift gate is conservative evidence, not proof of alignment. All
composites still need full semantic verification. Outside the saved mask the
decoded parent RGB pixels are copied exactly and saved losslessly.
"""
import base64
import hashlib
from io import BytesIO
import json
from pathlib import Path
import uuid

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps, ImageStat
import requests

from ..core.errors import HarnessError
from .regions import RegionUnavailable, resolve_regions

DEFAULTS = {"mode": "off", "padding": .25, "max_mask_fraction": .45,
            "max_context_error": .04, "aspect_tolerance": .015,
            "min_context_fraction": .20, "feather_pixels": 2}
MAX_BYTES = 40 * 1024 * 1024
MAX_PIXELS = 36_000_000


def settings(config=None):
    config = dict(config or {})
    if set(config) - set(DEFAULTS):
        raise ValueError("Unknown local_edit configuration")
    out = {**DEFAULTS, **config}
    if out["mode"] not in {"off", "auto", "required"}:
        raise ValueError("local_edit.mode must be off, auto or required")
    for key in ("padding", "max_mask_fraction", "max_context_error", "aspect_tolerance", "min_context_fraction"):
        if type(out[key]) not in (int, float) or not 0 < out[key] < 1:
            raise ValueError(f"Invalid local_edit.{key}")
    if type(out["feather_pixels"]) is not int or not 0 <= out["feather_pixels"] <= 16:
        raise ValueError("local_edit.feather_pixels must be an integer in [0,16]")
    return out


def load_image(ref):
    """Load selected artifacts only; bounded downloads and explicit RGB geometry."""
    ref = str(ref)
    try:
        if ref.startswith("data:image/"):
            header, encoded = ref.split(",", 1)
            if ";base64" not in header or len(encoded) > MAX_BYTES * 4 // 3 + 4:
                raise ValueError("Invalid or oversized image data")
            data = base64.b64decode(encoded, validate=True)
        elif ref.startswith(("https://", "http://")):
            with requests.get(ref, timeout=60, stream=True) as response:
                response.raise_for_status()
                data = bytearray()
                for chunk in response.iter_content(65536):
                    data.extend(chunk)
                    if len(data) > MAX_BYTES:
                        raise ValueError("Image download exceeds size limit")
        else:
            path = Path(ref.removeprefix("file://"))
            if path.stat().st_size > MAX_BYTES:
                raise ValueError("Image file exceeds size limit")
            data = path.read_bytes()
        if len(data) > MAX_BYTES:
            raise ValueError("Image exceeds size limit")
        with Image.open(BytesIO(data)) as img:
            if img.width * img.height > MAX_PIXELS or min(img.size) < 16:
                raise ValueError("Unsupported image dimensions")
            if getattr(img, "n_frames", 1) != 1:
                raise ValueError("Animated images are not supported")
            # Avoid silently flattening transparency into a different scene.
            if "A" in img.getbands() or "transparency" in img.info:
                if img.convert("RGBA").getchannel("A").getextrema()[0] < 255:
                    raise ValueError("Transparent images require an explicit background")
            return ImageOps.exif_transpose(img).convert("RGB")
    except Exception as exc:
        raise HarnessError(f"Cannot load local-edit image: {exc}", "local_image_unavailable") from exc


def pixel_digest(image):
    return hashlib.sha256(str(image.size).encode() + image.tobytes()).hexdigest()


def make_mask(size, regions, feather):
    mask = Image.new("L", size)
    draw = ImageDraw.Draw(mask)
    for x, y, right, bottom in regions.editable:
        draw.rectangle((x, y, right - 1, bottom - 1), fill=255)
    for x, y, right, bottom in regions.protected:
        draw.rectangle((x, y, right - 1, bottom - 1), fill=0)
    support = mask.copy()
    if feather:
        # Feather inward only. The support never expands into protected pixels.
        mask = ImageChops.multiply(mask, mask.filter(ImageFilter.GaussianBlur(feather)))
    return mask, support


class LocalEditor:
    def __init__(self, executor, directory, config):
        self.executor = executor
        self.directory = Path(directory)
        self.config = settings(config)

    def edit(self, image, target, parent, observation, plan, requested_mode="auto"):
        cfg = self.config
        source = load_image(image)
        regions = resolve_regions(image, parent, target, observation, plan, source.size, cfg["padding"])
        # Blending a removed object's boundary back in would leave a ghost rim.
        feather = 0 if regions.operation == "remove_instances" else cfg["feather_pixels"]
        mask, support = make_mask(source.size, regions, feather)
        fraction = ImageStat.Stat(support).mean[0] / 255
        if not 0 < fraction <= cfg["max_mask_fraction"]:
            raise RegionUnavailable("editable_area_too_large_or_empty")
        crop = source.crop(regions.context)
        context_mask = ImageChops.invert(support.crop(regions.context))
        if ImageStat.Stat(context_mask).mean[0] / 255 < cfg["min_context_fraction"]:
            raise RegionUnavailable("insufficient_preserved_context")
        receipt = {"mode": "crop_composite", "requested_mode": requested_mode, "executed_mode": "local", "parent_image": image, "parent_pixel_sha256": pixel_digest(source),
                   "source_size": list(source.size), **regions.to_dict(), "mask_fraction": fraction,
                   "status": "prepared", "settings": cfg, "effective_feather_pixels": feather}
        self.directory.mkdir(parents=True, exist_ok=True)
        folder = self.directory / uuid.uuid4().hex
        folder.mkdir()
        files = {name: str((folder / f"{name}.png").resolve())
                 for name in ("parent", "context", "mask", "support", "raw_candidate", "candidate", "composite")}
        receipt["artifacts"] = files
        source.save(files["parent"])
        crop.save(files["context"])
        mask.save(files["mask"])
        support.save(files["support"])
        manifest = folder / "receipt.json"
        def checkpoint():
            manifest.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
        instruction = self._instruction(target, regions)
        receipt["executed_instruction"] = instruction
        checkpoint()
        ledger = getattr(self.executor, "ledger", None)
        try:
            # ImageExecutor.edit owns the single paid attempt. No extra wrapper.
            result = self.executor.edit(files["context"], instruction)
            receipt["backend_result"] = result
            candidate = load_image(result)
            candidate.save(files["raw_candidate"])
            aspect_error = abs((candidate.width / candidate.height) / (crop.width / crop.height) - 1)
            receipt["aspect_error"] = aspect_error
            if aspect_error > cfg["aspect_tolerance"]:
                raise HarnessError("Edited crop changed aspect ratio", "local_geometry_changed")
            receipt["backend_size"] = list(candidate.size)
            if candidate.size != crop.size:
                candidate = candidate.resize(crop.size, Image.Resampling.LANCZOS)
            candidate.save(files["candidate"])
            difference = ImageChops.difference(crop, candidate)
            context_error = sum(ImageStat.Stat(difference, context_mask).mean) / (3 * 255)
            receipt["context_error"] = context_error
            if context_error > cfg["max_context_error"]:
                raise HarnessError("Edited crop changed preserved context", "local_context_changed")
            layer = source.copy()
            layer.paste(candidate, regions.context[:2])
            composite = Image.composite(layer, source, mask)
            outside = ImageChops.invert(support)
            delta = ImageChops.difference(source, composite)
            outside_delta = Image.composite(delta, Image.new("RGB", source.size), outside)
            if outside_delta.getbbox() is not None:
                raise HarnessError("Pixels outside edit support changed", "local_preservation_failed")
            if delta.getbbox() is None:
                raise HarnessError("Local edit returned unchanged pixels", "local_no_change")
            composite.save(files["composite"], format="PNG")
            # Check the actual encoded artifact, not only the in-memory buffer.
            if pixel_digest(load_image(files["composite"])) != pixel_digest(composite):
                raise HarnessError("Composite round-trip failed", "local_preservation_failed")
            receipt.update(status="composited_pending_semantic_verification", outside_changed_pixels=0,
                           output_pixel_sha256=pixel_digest(composite))
            checkpoint()
            if ledger is not None:
                ledger.record("local_edit_completed", receipt=str(manifest.resolve()), **receipt)
            return {"image": files["composite"], "executed_instruction": instruction,
                    "local_edit": {**receipt, "receipt": str(manifest.resolve())}}
        except Exception as exc:
            receipt.update(status="rejected", error_code=getattr(exc, "code", type(exc).__name__), error=str(exc))
            checkpoint()
            if ledger is not None:
                ledger.record("local_edit_rejected", receipt=str(manifest.resolve()), **receipt)
            raise

    @staticmethod
    def _instruction(target, regions):
        boxes = regions.to_dict()["crop_boxes"]
        action = (f"Remove exactly {len(regions.instance_ids)} selected complete instance(s) of {target.subject}; "
                  "fill their vacated regions with the surrounding background."
                  if regions.operation == "remove_instances" else
                  f"Change only the {target.attr_kind} of {target.subject} to {target.attr_value}.")
        return ("This is a context crop, not the full scene. Keep its aspect ratio, camera, framing, "
                "object outlines and positions unchanged. " + action +
                " The selected regions use normalized [left,top,right,bottom] crop coordinates: " + json.dumps(boxes) +
                ". Do not add objects or alter any unselected region. Preserve other properties and all other instances. "
                "Do not draw boxes, annotations, borders or text. Return the same view and composition.")
