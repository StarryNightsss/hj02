"""Read current and historical trajectories without inventing missing evidence."""

import json
from pathlib import Path


def load_trajectories(run_dir):
    directory = Path(run_dir) / "trajectories"
    trajectories = []
    for path in sorted(directory.glob("*.json")):
        row = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(row, dict):
            raise ValueError(f"Invalid trajectory object: {path}")
        row.setdefault("provenance", {})
        # Historical absence stays explicit: legacy records can be summarized,
        # but cannot establish a controlled comparison without its protocol.
        row["result_format"] = ("prepared-v1" if row["provenance"].get("experiment_protocol") else "legacy")
        trajectories.append(row)
    return trajectories
