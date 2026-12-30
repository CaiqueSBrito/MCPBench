import json
from pathlib import Path

from mcpbench.telemetry import tracing


def test_writes_completed_spans_with_ids_and_parent(tmp_path: Path) -> None:
    path = tmp_path / "trace.jsonl"
    with tracing(path) as tracer:
        with tracer.start_as_current_span("outer", attributes={"kind": "run"}):
            with tracer.start_as_current_span("inner") as span:
                span.set_attribute("attempt", 2)
        assert path.exists()
        rows = [json.loads(line) for line in path.read_text().splitlines()]

    assert [row["name"] for row in rows] == ["inner", "outer"]
    outer, inner = rows[1], rows[0]
    assert outer["parent_span_id"] is None
    assert inner["trace_id"] == outer["trace_id"]
    assert inner["parent_span_id"] == outer["span_id"]
    assert len(outer["trace_id"]) == 32
    assert len(inner["span_id"]) == 16
    assert inner["duration_ms"] >= 0
    assert inner["attributes"] == {"attempt": 2}
    assert outer["attributes"] == {"kind": "run"}
    assert inner["status"] == "UNSET"


def test_sensitive_attributes_are_not_exported(tmp_path: Path) -> None:
    path = tmp_path / "trace.jsonl"
    with tracing(path) as tracer:
        with tracer.start_as_current_span(
            "call",
            attributes={
                "operation": "invoke",
                "prompt": "private prompt",
                "answer": "private answer",
                "error": "private error",
                "api_key": "private secret",
            },
        ):
            pass

    row = json.loads(path.read_text())
    assert row["attributes"] == {"operation": "invoke"}
    assert "private" not in path.read_text()


def test_none_is_noop_and_creates_no_file(tmp_path: Path) -> None:
    path = tmp_path / "absent.jsonl"
    with tracing(None) as tracer:
        with tracer.start_as_current_span("not-recorded"):
            pass
    assert not path.exists()


def test_export_file_is_not_held_open_after_context(tmp_path: Path) -> None:
    path = tmp_path / "trace.jsonl"
    with tracing(path) as tracer:
        with tracer.start_as_current_span("one"):
            pass
    path.rename(tmp_path / "moved.jsonl")
    assert json.loads((tmp_path / "moved.jsonl").read_text())["name"] == "one"
