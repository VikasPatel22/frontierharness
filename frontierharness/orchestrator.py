"""Adaptive orchestrator with specialized subagent triad and self-healing error recovery."""

from __future__ import annotations
import time
from typing import List, Dict, Any, Optional, Set
from dataclasses import dataclass, field, asdict
from pathlib import Path

from .engine import ToolEngine
from .session import SessionManager
from .verifier import VerificationGate, VerificationReport
from .checkpoint import CheckpointManager
from .types import ToolResult


@dataclass
class SubagentRole:
    """Definition and permission sandbox for a specialized subagent."""
    name: str  # "explorer", "implementer", "verifier"
    allowed_tools: Set[str]
    description: str


ROLES: Dict[str, SubagentRole] = {
    "explorer": SubagentRole(
        name="explorer",
        allowed_tools={"read_file", "list_dir"},
        description="Read-only codebase exploration, file reading, and directory survey.",
    ),
    "implementer": SubagentRole(
        name="implementer",
        allowed_tools={"read_file", "list_dir", "edit_file", "write_file", "run_command"},
        description="Surgical diffing, code implementation, and environment manipulation.",
    ),
    "verifier": SubagentRole(
        name="verifier",
        allowed_tools={"read_file", "list_dir", "run_command"},
        description="Syntax auditing, test suite execution, and diff verification.",
    ),
}


@dataclass
class PlanStep:
    """Discrete step within an adaptive execution plan."""
    step_id: int
    title: str
    role: str  # explorer, implementer, verifier
    status: str = "pending"  # pending, in_progress, done, failed, skipped
    result: Optional[str] = None
    diagnostics: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class AdaptiveOrchestrator:
    """
    High-level agent harness orchestrator.
    
    Coordinates the Explorer -> Implementer -> Verifier subagent triad,
    enforces role permission boundaries, logs session traces, and automatically
    triggers self-healing error recovery loops.
    """

    def __init__(
        self,
        engine: ToolEngine,
        session: Optional[SessionManager] = None,
        verifier: Optional[VerificationGate] = None,
        checkpoint_manager: Optional[CheckpointManager] = None,
        max_recovery_attempts: int = 3,
    ):
        self.engine = engine
        self.session = session or SessionManager()
        self.verifier = verifier or VerificationGate(process_manager=engine.proc)
        self.checkpoint_mgr = checkpoint_manager or CheckpointManager(session_id=self.session.session_id)
        self.engine.checkpoint_manager = self.checkpoint_mgr
        self.max_recovery_attempts = max_recovery_attempts
        self.plan: List[PlanStep] = []
        self.current_step_index: int = 0
        self.active_role: str = "implementer"

    def set_plan(self, steps: List[Dict[str, str]]) -> List[PlanStep]:
        """Initialize or replace the execution plan."""
        self.plan = [
            PlanStep(
                step_id=i + 1,
                title=s["title"],
                role=s.get("role", "implementer"),
            )
            for i, s in enumerate(steps)
        ]
        self.current_step_index = 0
        self.session.append_event("plan_initialized", {"steps": [p.to_dict() for p in self.plan]})
        return list(self.plan)

    def execute_as_role(
        self,
        role: str,
        tool_name: str,
        args: Dict[str, Any],
    ) -> ToolResult:
        """
        Execute a tool while enforcing the subagent role's security boundaries.
        """
        role_def = ROLES.get(role.lower())
        if not role_def:
            raise ValueError(f"Unknown subagent role: '{role}'. Valid: {list(ROLES.keys())}")

        # Enforce tool boundary for role
        if tool_name not in role_def.allowed_tools:
            err_msg = (
                f"Security violation: Subagent '{role}' is not permitted to call '{tool_name}'. "
                f"Allowed tools: {sorted(list(role_def.allowed_tools))}"
            )
            res = ToolResult(
                call_id="rbac_denial",
                tool_name=tool_name,
                success=False,
                output="",
                error=err_msg,
            )
            self.session.append_event("role_violation", {"role": role, "tool": tool_name})
            return res

        # Create pre-execution state checkpoint
        self.checkpoint_mgr.create_checkpoint(
            f"{role}_{tool_name}",
            session_event_index=len(self.session.events),
        )

        # Log tool call event
        self.session.append_event("tool_call", {"role": role, "name": tool_name, "args": args})

        # Execute on engine
        result = self.engine.execute(tool_name=tool_name, args=args)

        # Log tool result event
        meta = dict(result.metadata or {})
        if "path" in args:
            meta["path"] = args["path"]

        self.session.append_event("tool_result", {
            "role": role,
            "tool_name": tool_name,
            "args": args,
            "success": result.success,
            "output": result.output,
            "error": result.error,
            "duration_ms": result.duration_ms,
            "metadata": meta,
        })

        return result

    def verify_and_heal(
        self,
        test_command: Optional[str] = None,
        cwd: Optional[str] = None,
    ) -> VerificationReport:
        """
        Run verification across all modified files in the session.
        If verification fails, injects a self-healing recovery step into the plan.
        """
        report = self.verifier.verify_change(
            modified_files=self.session.modified_files,
            test_command=test_command,
            cwd=cwd,
        )

        self.session.append_event("verification_report", report.to_dict())

        if not report.passed:
            # Self-healing: inject recovery step
            recovery_title = f"Self-healing: Fix failures detected by verification gate ({report.diagnostics[:60]}...)"
            recovery_step = PlanStep(
                step_id=len(self.plan) + 1,
                title=recovery_title,
                role="implementer",
                status="pending",
                diagnostics=report.diagnostics,
            )
            self.plan.append(recovery_step)
            self.session.append_event("plan_recovery_injected", recovery_step.to_dict())

        return report

    def render_plan(
        self,
        current_action: str = "In progress",
        thought_summary: Optional[str] = None,
    ) -> str:
        """Render the live task checklist to standard output or return as formatted string."""
        from .interactive import PlanRenderer
        return PlanRenderer.render(
            steps=[p.to_dict() for p in self.plan],
            current_action=current_action,
            thought_summary=thought_summary,
        )

    def undo(self) -> Dict[str, Any]:
        """Rewind the workspace and session memory to the immediately preceding checkpoint."""
        res = self.checkpoint_mgr.revert()
        if res.get("success"):
            idx = res.get("session_event_index", 0)
            self.session.events = self.session.events[:idx]
            self.session.append_event("session_undo", {
                "checkpoint_id": res.get("checkpoint_id"),
                "reverted_files": res.get("reverted_files"),
                "deleted_files": res.get("deleted_files"),
            })
        return res

    def rewind_to(self, checkpoint_id: str) -> Dict[str, Any]:
        """Rewind the workspace and session memory to a designated checkpoint ID."""
        res = self.checkpoint_mgr.revert(checkpoint_id=checkpoint_id)
        if res.get("success"):
            idx = res.get("session_event_index", 0)
            self.session.events = self.session.events[:idx]
            self.session.append_event("session_rewound", {
                "checkpoint_id": res.get("checkpoint_id"),
                "reverted_files": res.get("reverted_files"),
                "deleted_files": res.get("deleted_files"),
            })
        return res

    def get_status(self) -> Dict[str, Any]:
        """Return the holistic runtime state of the orchestrator and session."""
        return {
            "session_id": self.session.session_id,
            "total_steps": len(self.plan),
            "completed_steps": sum(1 for p in self.plan if p.status == "done"),
            "modified_files": list(self.session.modified_files),
            "token_budget": {
                "total_tokens": self.session.budget.total_tokens,
                "needs_compaction": self.session.budget.needs_compaction(),
            },
            "plan": [p.to_dict() for p in self.plan],
        }
