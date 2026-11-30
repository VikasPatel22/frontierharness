"""
agentharness: The high-speed, zero-dependency core tool execution & safety engine for AI agents.
Authored by Vikas Patel.
"""

from __future__ import annotations

from .engine import ToolEngine
from .filesystem import SafeFilesystem
from .process import SubprocessManager
from .types import (
    ToolCall,
    ToolResult,
    FileSpan,
    TaskHandle,
    ExecutionMetrics,
)
from .context import (
    strip_ansi,
    truncate_lines,
    truncate_bytes,
    format_observation,
)
from .exceptions import (
    HarnessError,
    PathTraversalError,
    FileOperationError,
    TargetNotFoundError,
    AmbiguousTargetError,
    CommandExecutionError,
    CommandTimeoutError,
)

__version__ = "0.1.0"
__author__ = "Vikas Patel"
__license__ = "MIT"

__all__ = [
    "ToolEngine",
    "SafeFilesystem",
    "SubprocessManager",
    "ToolCall",
    "ToolResult",
    "FileSpan",
    "TaskHandle",
    "ExecutionMetrics",
    "strip_ansi",
    "truncate_lines",
    "truncate_bytes",
    "format_observation",
    "HarnessError",
    "PathTraversalError",
    "FileOperationError",
    "TargetNotFoundError",
    "AmbiguousTargetError",
    "CommandExecutionError",
    "CommandTimeoutError",
]
