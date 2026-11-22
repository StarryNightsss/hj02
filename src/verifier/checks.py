"""Conservative explicit judgment conflicts; no claim of general text understanding."""
import re


def judgment_conflict(check):
    text = check.get("evidence", "")
    if not isinstance(text, str):
        return False
    negative = (r"(?:不满足|不符合|不成立|无法支持|不能支持)\s*[a-z_\u4e00-\u9fff]"
                r"|\b(?:does not|doesn't|cannot) satisfy\b|\b(?:relation|pose|property) is (?:contradicted|unsupported)\b")
    positive = r"(?:该关系|该动作|本项)(?:明确)?成立|\b(?:relation|pose|property) is supported\b"
    return bool(re.search(negative if check.get("state") == "supported" else positive,
                          text, re.I)) if check.get("state") in {"supported", "contradicted"} else False
