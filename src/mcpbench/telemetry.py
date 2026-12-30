"""Optional local OpenTelemetry tracing.

Use ``with tracing(Path("trace.jsonl")) as tracer`` and create spans with
``tracer.start_as_current_span(...)``. Finished spans are appended as one JSON
object per line; fields include trace/span/parent IDs, name, duration, status,
and safe attributes. Prompt, answer, error, and secret-like attributes are
excluded. Passing ``None`` yields a no-op tracer and creates no file. The
provider is scoped to this context and does not modify global tracing state.
"""

from __future__ import annotations

import json
import re
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter, SpanExportResult


_SENSITIVE_KEY = re.compile(
    r"(?:prompt|answer|error|secret|token|password|credential|api[_-]?key)", re.I
)


class _JsonlExporter(SpanExporter):
    """Small synchronous exporter; the SDK's SimpleSpanProcessor writes per span."""

    def __init__(self, path: Path) -> None:
        self._output = path.open("a", encoding="utf-8", buffering=1)
        self._lock = threading.Lock()

    def export(self, spans) -> SpanExportResult:
        rows = []
        for span in spans:
            parent = span.parent.span_id if span.parent is not None else None
            rows.append(
                {
                    "trace_id": f"{span.context.trace_id:032x}",
                    "span_id": f"{span.context.span_id:016x}",
                    "parent_span_id": f"{parent:016x}" if parent is not None else None,
                    "name": span.name,
                    "duration_ms": max(0, span.end_time - span.start_time) / 1_000_000,
                    "attributes": {
                        key: value
                        for key, value in span.attributes.items()
                        if key
                        in {
                            "gen_ai.usage.input_tokens",
                            "gen_ai.usage.output_tokens",
                            "mcpbench.tool_error",
                        }
                        or not _SENSITIVE_KEY.search(key)
                    },
                    "status": span.status.status_code.name,
                }
            )
        with self._lock:
            for row in rows:
                self._output.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
        return SpanExportResult.SUCCESS

    def shutdown(self) -> None:
        with self._lock:
            self._output.close()


@contextmanager
def tracing(path: Path | None) -> Iterator[trace.Tracer]:
    """Yield a scoped OTel tracer, exporting completed spans to local JSONL.

    ``path=None`` returns the OTel no-op tracer. The provider closes the file on exit.
    """
    if path is None:
        yield trace.NoOpTracer()
        return

    exporter = _JsonlExporter(path)
    provider = TracerProvider(shutdown_on_exit=False)
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    try:
        yield provider.get_tracer("mcpbench")
    finally:
        provider.shutdown()
