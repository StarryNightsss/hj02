"""Shared report parsing, local syntax repair and model-repair budget."""

import json
import re
from dataclasses import dataclass


POLICY = "closing_suffix_v1"


class ReportError(ValueError):
    """A response-format failure, distinct from transport/authentication errors."""

    def __init__(self, code, detail, *, repairable=True):
        self.code = code
        self.repairable = repairable
        super().__init__(detail)


@dataclass
class RepairBudget:
    limit: int
    used: int = 0

    def take(self):
        if self.used >= self.limit:
            return False
        self.used += 1
        return True


def _unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ReportError("duplicate_json_key", "Duplicate JSON property: " + key[:80])
        result[key] = value
    return result


def _reject_constant(name):
    raise ReportError("invalid_json_constant", "Invalid JSON constant: " + name)


def _decode(text):
    return json.loads(text, object_pairs_hook=_unique_fields, parse_constant=_reject_constant)


def output_schema_errors(out):
    if not isinstance(out, dict):
        return ["response_not_object"]
    if "verdicts" not in out:
        return ["missing_verdicts_array"]
    if not isinstance(out["verdicts"], list):
        return ["verdicts_not_array"]
    errors = []
    for index, row in enumerate(out["verdicts"]):
        if not isinstance(row, dict):
            errors.append(f"verdict_{index}_not_object")
        elif not isinstance(row.get("constraint_id"), str) or not isinstance(row.get("observation"), dict):
            errors.append(f"verdict_{index}_missing_id_or_observation")
    return errors


def parse_report(text):
    """Local repairs never invent missing evidence or rearrange nested records."""
    if not isinstance(text, str) or not text.strip():
        raise ReportError("empty_response", "Judge returned empty or non-text report")
    original = text
    steps = []
    fence = re.fullmatch(r"\s*```(?:json)?\s*(.*?)\s*```\s*", text, re.S)
    if fence:
        text = fence.group(1)
        steps.append("remove_outer_json_fence")
    try:
        report, suffix = parse_tool_arguments(text)
        if isinstance(report, str):
            report, nested = parse_tool_arguments(report)
            steps.append("decode_json_string_once")
            suffix = nested or suffix
    except ReportError:
        raise
    except (json.JSONDecodeError, ValueError, TypeError) as exc:
        raise ReportError("invalid_json", str(exc)) from exc
    errors = output_schema_errors(report)
    if errors or not report.get("verdicts"):
        raise ReportError("invalid_report_structure", ", ".join(errors) or "Empty verdicts array")
    receipt = suffix
    if steps:
        receipt = {"policy": "report_local_v1", "status": "repaired", "steps": steps,
                   "edit_count": (suffix or {}).get("edit_count", 0),
                   "syntax_repair": suffix, "repaired_arguments": json.dumps(report, ensure_ascii=False)}
    if receipt:
        receipt["original_length"] = len(original)
    return report, receipt


def _distance(left, right):
    previous = list(range(len(right) + 1))
    for i, a in enumerate(left, 1):
        current = [i]
        for j, b in enumerate(right, 1):
            current.append(min(current[-1] + 1, previous[j] + 1, previous[j - 1] + (a != b)))
        previous = current
    return previous[-1]


def parse_tool_arguments(text):
    """Return (value, repair receipt); never add values, fields or observations.

    Only a final sequence of closing brackets may change, by at most two
    single-character edits. Interior syntax errors and unfinished strings remain
    errors. The caller must still validate the report schema and evidence.
    """
    if not isinstance(text, str):
        raise ValueError("Tool arguments must be a JSON string")
    try:
        return _decode(text), None
    except json.JSONDecodeError as original:
        end = len(text.rstrip())
        start = end
        while start and (text[start - 1] in "}]" or text[start - 1].isspace()):
            start -= 1
        if start == end or original.pos < start:
            raise
        prefix = text[:start]
        stack = []
        quoted = escaped = False
        for char in prefix:
            if quoted:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == '"':
                    quoted = False
            elif char == '"':
                quoted = True
            elif char in "{[":
                stack.append(char)
                if len(stack) > 64:
                    raise original
            elif char in "}]":
                if not stack or (stack[-1], char) not in (("{", "}"), ("[", "]")):
                    raise original
                stack.pop()
        if quoted or not stack:
            raise original
        before = "".join(char for char in text[start:end] if not char.isspace())
        after = "".join("}" if char == "{" else "]" for char in reversed(stack))
        if len(before) > 128 or not 1 <= (edits := _distance(before, after)) <= 2:
            raise original
        repaired = prefix + after
        try:
            value = _decode(repaired)
        except json.JSONDecodeError:
            raise original
        return value, {"policy": POLICY, "status": "repaired", "edit_count": edits,
                       "error_position": original.pos, "suffix_start": start,
                       "original_suffix": before, "repaired_suffix": after,
                       "repaired_arguments": repaired}
