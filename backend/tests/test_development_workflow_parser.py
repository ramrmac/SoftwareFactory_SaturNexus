"""Focused contract tests for the Foundation 1K structured-output parser."""

import json

import pytest

from app.modules.development_workflow.exceptions import WorkflowValidationError
from app.modules.development_workflow.service import DevelopmentWorkflowService
from app.modules.execution_manager.contracts import MAX_RESULT_BYTES


def _payload(**overrides: object) -> dict:
    payload = {
        "solution_summary": "Create a greeting file.",
        "operations": [
            {
                "operation_type": "CREATE",
                "relative_path": "src/greeting.py",
                "proposed_content": "print('hello')\n",
                "justification": "Satisfies the greeting criterion.",
                "related_criteria": ["greeting exists"],
            }
        ],
        "unresolved_limitations": [],
    }
    payload.update(overrides)
    return payload


def _encoded_payload(**overrides: object) -> str:
    return json.dumps(_payload(**overrides), ensure_ascii=False)


def test_parser_accepts_direct_json_and_returns_validated_proposal() -> None:
    result = DevelopmentWorkflowService._parse_structured_output(_encoded_payload())

    assert result.solution_summary == "Create a greeting file."
    assert len(result.operations) == 1
    assert result.operations[0].relative_path == "src/greeting.py"


def test_parser_accepts_one_complete_json_markdown_block() -> None:
    raw = "```json\n" + _encoded_payload() + "\n```"

    result = DevelopmentWorkflowService._parse_structured_output(raw)

    assert result.operations[0].operation_type.value == "CREATE"


def test_parser_accepts_outer_whitespace() -> None:
    raw = "  \n\t" + _encoded_payload() + "\n  \t"

    result = DevelopmentWorkflowService._parse_structured_output(raw)

    assert result.operations[0].proposed_content == "print('hello')\n"


@pytest.mark.parametrize(
    ("case", "paths"),
    [
        ("valid relative path", ["src/example.py"]),
        ("parent traversal", ["../escape.py"]),
        ("nested traversal", ["folder/../../escape.py"]),
        ("POSIX absolute path", ["/tmp/escape.py"]),
        ("Windows absolute path", [r"C:\\temp\\escape.py"]),
        ("alternate separators with traversal", [r"folder\\..\\..\\escape.py"]),
        ("empty path", [""]),
        ("duplicate path", ["src/example.py", r"src\\example.py"]),
    ],
)
def test_parser_explicitly_validates_operation_paths(case: str, paths: list[str]) -> None:
    operations = [
        {
            "operation_type": "CREATE",
            "relative_path": path,
            "proposed_content": "print('hello')\n",
            "justification": "Satisfies the greeting criterion.",
            "related_criteria": ["greeting exists"],
        }
        for path in paths
    ]
    raw = _encoded_payload(operations=operations)

    if case == "valid relative path":
        result = DevelopmentWorkflowService._parse_structured_output(raw)
        assert result.operations[0].relative_path == "src/example.py"
    else:
        with pytest.raises(WorkflowValidationError):
            DevelopmentWorkflowService._parse_structured_output(raw)


@pytest.mark.parametrize(
    ("case", "raw"),
    [
        ("malformed JSON", '{"solution_summary":'),
        ("incomplete Markdown block", "```json\n" + _encoded_payload()),
        ("text before block", "prefix\n```json\n" + _encoded_payload() + "\n```"),
        ("text after block", "```json\n" + _encoded_payload() + "\n```\ntrailing"),
        (
            "multiple JSON blocks",
            "```json\n" + _encoded_payload() + "\n```\n```json\n{}\n```",
        ),
        ("truncated JSON", _encoded_payload()[:-2]),
        ("unknown field", _encoded_payload(unexpected="rejected")),
        ("empty operations", _encoded_payload(operations=[])),
        (
            "DELETE operation",
            _encoded_payload(
                operations=[
                    {
                        "operation_type": "DELETE",
                        "relative_path": "src/greeting.py",
                        "proposed_content": "x",
                        "justification": "Not permitted.",
                        "related_criteria": ["greeting exists"],
                    }
                ]
            ),
        ),
        ("path traversal", _encoded_payload(operations=[
            {
                "operation_type": "CREATE",
                "relative_path": "../escape.py",
                "proposed_content": "x",
                "justification": "Not permitted.",
                "related_criteria": ["greeting exists"],
            }
        ])),
        ("empty response", "   \n\t"),
        ("response over configured limit", "x" * (MAX_RESULT_BYTES + 1)),
    ],
)
def test_parser_rejects_invalid_contract_inputs(case: str, raw: str) -> None:
    with pytest.raises(WorkflowValidationError):
        DevelopmentWorkflowService._parse_structured_output(raw)

