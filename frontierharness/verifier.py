"""Automated verification gates, syntax validators, and test audit runners."""

from __future__ import annotations
import ast
import json
from pathlib import Path
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any

from .process import SubprocessManager
from .types import ToolResult


@dataclass
class VerificationReport:
    """Consolidated outcome of verification checks."""
    passed: bool
    syntax_ok: bool
    tests_ok: bool
    diagnostics: Optional[str] = None
    details: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "passed": self.passed,
            "syntax_ok": self.syntax_ok,
            "tests_ok": self.tests_ok,
            "diagnostics": self.diagnostics,
            "details": self.details,
        }


class VerificationGate:
    """
    Automated gate that inspects code changes before allowing agent task completion.
    
    Verifies language syntax, runs automated test runners, and compiles failure diagnostics
    to drive self-healing agent loops.
    """

    def __init__(
        self,
        process_manager: Optional[SubprocessManager] = None,
        test_command: Optional[str] = None,
    ):
        self.proc = process_manager or SubprocessManager()
        self.test_command = test_command

    def check_syntax(self, file_path: str) -> Tuple[bool, Optional[str]]:
        """Validate syntax of modified file depending on file extension."""
        p = Path(file_path)
        if not p.exists():
            return False, f"File does not exist: {file_path}"

        suffix = p.suffix.lower()

        try:
            with open(p, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()

            if suffix == ".py":
                ast.parse(content, filename=str(p))
            elif suffix == ".json":
                json.loads(content)
            # Additional extensions pass through
            return True, None
        except SyntaxError as e:
            return False, f"Python SyntaxError in {p.name} line {e.lineno}: {e.msg}"
        except json.JSONDecodeError as e:
            return False, f"JSONDecodeError in {p.name} line {e.lineno}: {e.msg}"
        except Exception as e:
            return False, f"Syntax verification failed: {e}"

    def run_tests(self, custom_command: Optional[str] = None, cwd: Optional[str] = None) -> ToolResult:
        """Run the configured or specified test suite."""
        cmd = custom_command or self.test_command
        if not cmd:
            return ToolResult(
                call_id="test_skip",
                tool_name="verify_tests",
                success=True,
                output="No test command configured; skipping test gate.",
            )

        return self.proc.run_command(command=cmd, cwd=cwd, timeout_seconds=60.0)

    def verify_change(
        self,
        modified_files: List[str],
        test_command: Optional[str] = None,
        cwd: Optional[str] = None,
    ) -> VerificationReport:
        """Execute full verification pipeline across modified files and test suites."""
        syntax_ok = True
        diagnostics: List[str] = []

        # 1. Syntax check on all modified files
        for f in modified_files:
            ok, err = self.check_syntax(f)
            if not ok and err:
                syntax_ok = False
                diagnostics.append(err)

        if not syntax_ok:
            return VerificationReport(
                passed=False,
                syntax_ok=False,
                tests_ok=False,
                diagnostics="\n".join(diagnostics),
                details={"stage": "syntax_validation"},
            )

        # 2. Automated test run
        test_res = self.run_tests(custom_command=test_command, cwd=cwd)
        tests_ok = test_res.success

        if not tests_ok:
            diag_output = test_res.output or test_res.error or "Test execution failed."
            return VerificationReport(
                passed=False,
                syntax_ok=True,
                tests_ok=False,
                diagnostics=f"Automated tests failed:\n{diag_output}",
                details={"stage": "test_execution", "exit_code": test_res.metadata.get("exit_code")},
            )

        return VerificationReport(
            passed=True,
            syntax_ok=True,
            tests_ok=True,
            diagnostics=None,
            details={"stage": "complete", "verified_files": modified_files},
        )
