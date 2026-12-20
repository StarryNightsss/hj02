import json

import pytest

from src.core.report_repair import parse_tool_arguments


def test_valid_arguments_unchanged():
    value = {"verdicts": [{"constraint_id": "c1", "observation": {}}]}
    assert parse_tool_arguments(json.dumps(value)) == (value, None)


@pytest.mark.parametrize("suffix", ["}]}", "}}}}", "}}]}}"])
def test_only_closing_suffix_changes(suffix):
    prefix = '{"verdicts":[{"constraint_id":"c1","observation":{"evidence":"literal } ] and \\\" quote"'
    expected_suffix = "}}]}"
    value, receipt = parse_tool_arguments(prefix + suffix)
    assert value["verdicts"][0]["observation"]["evidence"] == 'literal } ] and " quote'
    assert receipt["repaired_arguments"] == prefix + expected_suffix
    assert receipt["edit_count"] <= 2


@pytest.mark.parametrize("text", [
    '{"verdicts":[{"observation":{"evidence":"unfinished}}]}',
    '{"verdicts":[{"constraint_id":"c1" "observation":{}}]}',
    '{"verdicts":[{"observation":{"evidence":tru}}]}',
    '{"verdicts":[{"observation":',
    '{"verdicts":[{"observation":{"evidence":"ok"}}]} garbage',
    '{"verdicts":[{"observation":{"evidence":"ok"}}]}}}}}}}}',
])
def test_ambiguous_or_interior_errors_are_rejected(text):
    with pytest.raises(json.JSONDecodeError):
        parse_tool_arguments(text)
