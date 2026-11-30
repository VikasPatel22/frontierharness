"""Data structures and types for agentharness."""

from __future__ import annotations
from dataclasses import dataclass, field, asdict
from typing import Dict, Any, Optional, List
import time
import uuid


@dataclass
class ToolCall:
    """Represents an agent invocation of a tool."""
    name: str
    args: Dict[str, Any] = field(default_factory=dict)
    call_id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> ToolCall:
        return cls(
            name=data["name"],
            args=data.get("args", {}),
            call_id=data.get("call_id", str(uuid.uuid4())[:8]),
            timestamp=data.get("timestamp", time.time()),
        )


@dataclass
class ToolResult:
    """Encapsulates the execution output and telemetry of a tool."""
    call_id: str
    tool_name: str
    success: bool
    output: str
    error: Optional[str] = None
    duration_ms: float = 0.0
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class FileSpan:
    """Represents a bounded window of lines and bytes read from a file."""
    path: str
    start_line: int
    end_line: int
    total_lines: int
    total_bytes: int
    content: str
    has_more: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class TaskHandle:
    """Handle for background and foreground subprocess tasks."""
    task_id: str
    command: str
    pid: Optional[int]
    started_at: float
    status: str = "running"  # running, completed, failed, killed
    exit_code: Optional[int] = None
    duration_ms: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ExecutionMetrics:
    """Aggregated latency and operational telemetry."""
    total_calls: int = 0
    successful_calls: int = 0
    failed_calls: int = 0
    total_duration_ms: float = 0.0
    p50_duration_ms: float = 0.0
    p95_duration_ms: float = 0.0
    latencies: List[float] = field(default_factory=list)

    def record(self, duration_ms: float, success: bool) -> None:
        self.total_calls += 1
        if success:
            self.successful_calls += 1
        else:
            self.failed_calls += 1
        self.total_duration_ms += duration_ms
        self.latencies.append(duration_ms)
        sorted_latencies = sorted(self.latencies)
        n = len(sorted_latencies)
        if n > 0:
            self.p50_duration_ms = sorted_latencies[int(n * 0.50)]
            self.p95_duration_ms = sorted_latencies[int(n * 0.95)]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "total_calls": self.total_calls,
            "successful_calls": self.successful_calls,
            "failed_calls": self.failed_calls,
            "total_duration_ms": round(self.total_duration_ms, 3),
            "p50_duration_ms": round(self.p50_duration_ms, 3),
            "p95_duration_ms": round(self.p95_duration_ms, 3),
        }
