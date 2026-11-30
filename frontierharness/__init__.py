"""
frontierharness: The high-speed, zero-dependency core tool execution & safety engine for frontier AI agents.
"""

from __future__ import annotations

from .engine import ToolEngine
from .filesystem import SafeFilesystem
from .process import SubprocessManager, DockerSandbox
from .session import SessionManager, SessionEvent, TokenBudget
from .verifier import VerificationGate, VerificationReport
from .checkpoint import Checkpoint, CheckpointManager
from .skills import Skill, SkillManager
from .prompt import PromptBuilder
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

__version__ = "0.1.2"
__author__ = "FrontierHarness Core Team"
__license__ = "MIT"

__all__ = [
    # Core Engine
    "ToolEngine",
    "SafeFilesystem",
    "SubprocessManager",
    "DockerSandbox",
    # Frontier Cognitive & Orchestration
    "AdaptiveOrchestrator",
    "SubagentRole",
    "PlanStep",
    "ROLES",
    "SessionManager",
    "SessionEvent",
    "TokenBudget",
    "Checkpoint",
    "CheckpointManager",
    "Skill",
    "SkillManager",
    "PromptBuilder",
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
