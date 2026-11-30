"""Subprocess execution manager with timeouts, output sanitization, and background tasks."""

from __future__ import annotations
import subprocess
import time
import os
import sys
import uuid
from typing import Optional, Dict, Any, List
from pathlib import Path

from .types import ToolResult, TaskHandle
from .context import format_observation
from .exceptions import CommandTimeoutError, CommandExecutionError


class SubprocessManager:
    """
    Subprocess execution manager designed for AI agent environments.
    
    Provides bounded execution timeouts, ANSI stripping, context window
    truncation, and background task management.
    """

    def __init__(self, default_cwd: Optional[str] = None):
        self.default_cwd = default_cwd or os.getcwd()
        self._background_tasks: Dict[str, subprocess.Popen] = {}
        self._task_metadata: Dict[str, TaskHandle] = {}

    def run_command(
        self,
        command: str,
        cwd: Optional[str] = None,
        timeout_seconds: float = 30.0,
        env: Optional[Dict[str, str]] = None,
        max_lines: int = 400,
        max_bytes: int = 65536,
        call_id: Optional[str] = None,
    ) -> ToolResult:
        """
        Execute a command synchronously with a strict deadline and bounded output.
        """
        cid = call_id or str(uuid.uuid4())[:8]
        effective_cwd = cwd or self.default_cwd
        merged_env = os.environ.copy()
        if env:
            merged_env.update(env)

        start_time = time.perf_counter()
        try:
            proc = subprocess.run(
                command,
                cwd=effective_cwd,
                shell=True,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                env=merged_env,
                errors="replace",
            )
            duration_ms = (time.perf_counter() - start_time) * 1000.0

            raw_output = proc.stdout
            if proc.stderr:
                raw_output = f"{raw_output}\n[STDERR]\n{proc.stderr}" if raw_output else proc.stderr

            formatted = format_observation(
                raw_output,
                max_lines=max_lines,
                max_bytes=max_bytes,
            )

            is_success = (proc.returncode == 0)
            return ToolResult(
                call_id=cid,
                tool_name="run_command",
                success=is_success,
                output=formatted,
                error=None if is_success else f"Exit code {proc.returncode}",
                duration_ms=duration_ms,
                metadata={
                    "command": command,
                    "exit_code": proc.returncode,
                    "cwd": effective_cwd,
                },
            )

        except subprocess.TimeoutExpired as e:
            duration_ms = (time.perf_counter() - start_time) * 1000.0
            raw_stdout = e.stdout.decode("utf-8", errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
            raw_stderr = e.stderr.decode("utf-8", errors="replace") if isinstance(e.stderr, bytes) else (e.stderr or "")
            combined = f"{raw_stdout}\n{raw_stderr}".strip()
            formatted = format_observation(combined, max_lines=max_lines, max_bytes=max_bytes)

            return ToolResult(
                call_id=cid,
                tool_name="run_command",
                success=False,
                output=formatted,
                error=f"Command timed out after {timeout_seconds} seconds",
                duration_ms=duration_ms,
                metadata={
                    "command": command,
                    "timeout_seconds": timeout_seconds,
                    "cwd": effective_cwd,
                },
            )

        except Exception as e:
            duration_ms = (time.perf_counter() - start_time) * 1000.0
            return ToolResult(
                call_id=cid,
                tool_name="run_command",
                success=False,
                output="",
                error=str(e),
                duration_ms=duration_ms,
                metadata={"command": command, "cwd": effective_cwd},
            )

    def start_background(
        self,
        command: str,
        cwd: Optional[str] = None,
        env: Optional[Dict[str, str]] = None,
    ) -> TaskHandle:
        """Spawn a non-blocking background task."""
        effective_cwd = cwd or self.default_cwd
        merged_env = os.environ.copy()
        if env:
            merged_env.update(env)

        task_id = f"task_{uuid.uuid4().hex[:8]}"
        proc = subprocess.Popen(
            command,
            cwd=effective_cwd,
            shell=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=merged_env,
        )

        handle = TaskHandle(
            task_id=task_id,
            command=command,
            pid=proc.pid,
            started_at=time.time(),
            status="running",
        )

        self._background_tasks[task_id] = proc
        self._task_metadata[task_id] = handle
        return handle

    def get_task_status(self, task_id: str) -> Optional[TaskHandle]:
        """Poll the current status of a background task."""
        handle = self._task_metadata.get(task_id)
        proc = self._background_tasks.get(task_id)
        if not handle or not proc:
            return None

        poll_result = proc.poll()
        if poll_result is None:
            handle.status = "running"
        else:
            handle.exit_code = poll_result
            handle.status = "completed" if poll_result == 0 else "failed"
            handle.duration_ms = (time.time() - handle.started_at) * 1000.0

        return handle

    def kill_task(self, task_id: str) -> bool:
        """Terminate a running background task."""
        proc = self._background_tasks.get(task_id)
        handle = self._task_metadata.get(task_id)
        if not proc or not handle:
            return False

        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                proc.kill()
            handle.status = "killed"
            handle.exit_code = -9
            return True
        return False

    def list_tasks(self) -> List[TaskHandle]:
        """Return list of all managed background tasks with up-to-date statuses."""
        results: List[TaskHandle] = []
        for tid in list(self._task_metadata.keys()):
            status = self.get_task_status(tid)
            if status:
                results.append(status)
        return results
