"""Event V1 names and envelope remain compatible across foundations."""

from datetime import datetime
from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError

from app.modules.event_system.contracts import (
    SUPPORTED_EVENT_TYPES,
    EventCreate,
    EventEnvelope,
    _EVENT_TYPE_PATTERN,
)


def test_historical_and_task_event_types_are_registered_and_valid() -> None:
    expected = {
        "factory.initialized",
        "factory.identity.created",
        "factory.identity.updated",
        "factory.configuration.changed",
        "project.created",
        "project.updated",
        "project.archived",
        "project.restored",
        "task.created",
        "task.updated",
        "task.status_changed",
        "task.completed",
        "task.cancelled",
    }
    assert expected <= SUPPORTED_EVENT_TYPES
    for event_type in expected:
        assert EventCreate(event_type=event_type, source_module="event_system").event_type == event_type


def test_event_name_grammar_accepts_authorized_segment_separators() -> None:
    for event_type in (
        "factory.initialized",
        "project.created",
        "task.created",
        "task.status_changed",
        "task.configuration-updated",
        "task.v2.status_changed",
    ):
        assert _EVENT_TYPE_PATTERN.fullmatch(event_type)


@pytest.mark.parametrize(
    "event_type",
    [
        "Task.created",
        "task status_changed",
        ".task.created",
        "task..created",
        "task__status_changed",
        "task._status_changed",
        "task.status_changed_",
        "task@created",
        "",
    ],
)
def test_invalid_event_names_are_rejected(event_type: str) -> None:
    assert not _EVENT_TYPE_PATTERN.fullmatch(event_type)
    with pytest.raises(ValidationError):
        EventCreate(event_type=event_type, source_module="event_system")


def test_event_envelope_fields_and_types_are_unchanged() -> None:
    expected_annotations = {
        "event_id": UUID,
        "event_type": str,
        "occurred_at": datetime,
        "recorded_at": datetime,
        "source_module": str,
        "correlation_id": UUID,
        "causation_id": UUID | None,
        "schema_version": int,
        "payload": dict[str, Any],
    }
    assert set(EventEnvelope.model_fields) == set(expected_annotations)
    assert {
        name: field.annotation for name, field in EventEnvelope.model_fields.items()
    } == expected_annotations
    assert EventCreate.model_fields["schema_version"].default == 1
    assert EventEnvelope.model_fields["schema_version"].is_required()


def test_event_payload_validation_and_envelope_identity_are_unchanged() -> None:
    with pytest.raises(ValidationError):
        EventCreate(
            event_type="task.status_changed",
            source_module="task_manager",
            payload={"event_type": "forged"},
        )
    with pytest.raises(ValidationError):
        EventCreate(
            event_type="task.status_changed",
            source_module="task_manager",
            payload={"api_key": "not allowed"},
        )
    with pytest.raises(ValidationError):
        EventCreate(
            event_type="task.status_changed",
            source_module="task_manager",
            payload={"number": float("nan")},
        )
