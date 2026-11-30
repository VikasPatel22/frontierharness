"""
agentharness: The high-speed, zero-dependency core tool execution & safety engine for AI agents.
Authored by Vikas Patel.
"""

from __future__ import annotations

from .engine import ToolEngine
from .filesystem import SafeFilesystem
from .process import SubprocessManager
from .session import SessionManager, SessionEvent, TokenBudget
from .verifier import VerificationGate, VerificationReport
from .orchestrator import AdaptiveOrchestrator, SubagentRole, PlanStep, ROLES
from .interactive import DiffViewer, PlanRenderer, ApprovalGate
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
    # Core Engine
    "ToolEngine",
    "SafeFilesystem",
    "SubprocessManager",
    # Frontier Cognitive & Orchestration
    "AdaptiveOrchestrator",
    "SubagentRole",
    "PlanStep",
    "ROLES",
    "SessionManager",
    "SessionEvent",
    "TokenBudget",
    "VerificationGate",
    "VerificationReport",
    # Interactive UI & Diff Gates
    "DiffViewer",
    "PlanRenderer",
    "ApprovalGate",
    # Types & Telemetry
    "ToolCall",
    "ToolResult",
    "FileSpan",
    "TaskHandle",
    "ExecutionMetrics",
    # Context Protection
    "strip_ansi",
    "truncate_lines",
    "truncate_bytes",
    "format_observation",
    # Exceptions
    "HarnessError",
    "PathTraversalError",
    "FileOperationError",
    "TargetNotFoundError",
    "AmbiguousTargetError",
    "CommandExecutionError",
    "CommandTimeoutError",
]
