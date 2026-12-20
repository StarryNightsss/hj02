import pytest

from src.verifier.judge import output_schema_errors


@pytest.mark.parametrize("response,expected", [
    ({"report text containing escaped JSON": True}, ["missing_verdicts_array"]),
    ({"verdicts": "[]"}, ["verdicts_not_array"]),
    ([], ["response_not_object"]),
    ({"verdicts": [True]}, ["verdict_0_not_object"]),
    ({"verdicts": [{"constraint_id": "c1"}]}, ["verdict_0_missing_id_or_observation"]),
    ({"verdicts": [{"constraint_id": "c1", "observation": {}}]}, []),
])
def test_report_envelope(response, expected):
    assert output_schema_errors(response) == expected
