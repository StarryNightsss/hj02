"""Local provenance only: hashes and versions, never environment secrets."""
import hashlib
import importlib.metadata
import json
import platform
from pathlib import Path


def digest_file(path):
    path = Path(path)
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
    except OSError:
        return None


def digest_json(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def redact(value):
    if isinstance(value, dict):
        sensitive = {"key", "api_key", "secret", "token", "access_token", "refresh_token", "password", "authorization"}
        return {k: "[REDACTED]" if k.lower() in sensitive or k.lower().endswith(("_api_key", "_secret", "_password"))
                else redact(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value]
    if isinstance(value, str) and "://" in value:
        from urllib.parse import urlsplit, urlunsplit
        u = urlsplit(value)
        return urlunsplit((u.scheme, u.netloc.split("@")[-1], u.path, "", ""))
    return value


def collect_provenance(data_path=None, prompt_ids=None):
    project = Path(__file__).resolve().parents[2]
    skills = {str(p.relative_to(project)).replace("\\", "/"): digest_file(p)
              for p in sorted((project / "src/skills").rglob("*.md"))}
    sources = {str(p.relative_to(project)).replace("\\", "/"): digest_file(p)
               for base in ("src", "scripts", "tools") for p in sorted((project / base).rglob("*.py"))}
    versions = {}
    for name in ("requests", "PyYAML", "pytest", "Pillow"):
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = "not_installed"
    return {"python": platform.python_version(), "dependencies": versions,
            "requirements_sha256": digest_file(project / "requirements.txt"),
            "data_sha256": digest_file(data_path) if data_path else None,
            "data_path": str(data_path) if data_path else None,
            "prompt_ids": list(prompt_ids or []), "skill_files": skills,
            "skills_sha256": digest_json(skills), "source_sha256": digest_json(sources)}


def load_initial_trajectory(path, prompt):
    from ..verifier.acceptance import assess
    from ..data.constraints import Constraint
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("prompt") != prompt:
        raise ValueError("Initial trajectory belongs to a different prompt")
    rows = data.get("rounds") or []
    row = rows[0] if rows else {}
    result = assess(data.get("constraints"), row.get("verdicts"))
    if not result.complete or not row.get("image") or row.get("verified") is False:
        raise ValueError("Initial trajectory has no verified initial candidate")
    image = row["image"]
    local = row.get("local")
    if local:
        artifact = Path(path).resolve().parent.parent / local
        if artifact.is_file():
            image = str(artifact)
    return image, [Constraint.from_dict(c) for c in data["constraints"]]
