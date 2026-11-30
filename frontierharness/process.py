"""Subprocess execution manager with timeouts, output sanitization, background tasks, and Docker sandboxing."""

from __future__ import annotations
import subprocess
import time
import os
import sys
import uuid
import shutil
from typing import Optional, Dict, Any, List
from pathlib import Path

from .types import ToolResult, TaskHandle
from .context import format_observation
from .exceptions import CommandTimeoutError, CommandExecutionError, HarnessError


class DockerSandbox:
    """
    Executes commands inside an isolated Docker container with strict boundaries.
    
    Provides file system volume mapping, network isolation, memory limits,
    and CPU quota enforcement.
    """

    def __init__(
        self,
        image: str = "python:3.11-slim",
        workspace_dir: Optional[str] = None,
        container_workspace: str = "/workspace",
        network_disabled: bool = True,
        memory_limit: str = "1g",
        cpu_quota: float = 1.0,
    ):
        self.image = image
        self.workspace_dir = workspace_dir or os.getcwd()
        self.container_workspace = container_workspace
        self.network_disabled = network_disabled
        self.memory_limit = memory_limit
        self.cpu_quota = cpu_quota

    @staticmethod
    def is_available() -> bool:
        """Check if Docker CLI and daemon are operational."""
        if not shutil.which("docker"):
            return False
        try:
            res = subprocess.run(
                ["docker", "info"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=3.0,
            )
            return res.returncode == 0
        except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
            return False

    def build_docker_command(
        self,
        command: str,
        env: Optional[Dict[str, str]] = None,
    ) -> List[str]:
        """Construct the complete docker run command invocation arguments."""
        host_workspace = str(Path(self.workspace_dir).resolve()).replace("\\", "/")

        cmd_args = [
            "docker", "run", "--rm",
            "-v", f"{host_workspace}:{self.container_workspace}:rw",
            "-w", self.container_workspace,
        ]

        if self.network_disabled:
            cmd_args.extend(["--network", "none"])

        if self.memory_limit:
            cmd_args.extend(["-m", self.memory_limit])

        if self.cpu_quota:
            cmd_args.append(f"--cpus={self.cpu_quota}")

        if env:
            for k, v in env.items():
                cmd_args.extend(["-e", f"{k}={v}"])

        cmd_args.extend([self.image, "/bin/sh", "-c", command])
        return cmd_args


class SubprocessManager:
    """
    Subprocess execution manager designed for AI agent environments.
    
    Provides bounded execution timeouts, ANSI stripping, context window
    truncation, background task management, and optional Docker sandboxing.
    """

    def __init__(
        self,
        default_cwd: Optional[str] = None,
        docker_sandbox: Optional[DockerSandbox] = None,
        use_docker: bool = False,
    ):
        self.default_cwd = default_cwd or os.getcwd()
        self.docker_sandbox = docker_sandbox
        self.use_docker = use_docker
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
        use_docker: Optional[bool] = None,
    ) -> ToolResult:
        """
        Execute a command synchronously with a strict deadline and bounded output.
        """
        cid = call_id or str(uuid.uuid4())[:8]
        effective_cwd = cwd or self.default_cwd
        should_use_docker = self.use_docker if use_docker is None else use_docker

        start_time = time.perf_counter()

        if should_use_docker:
            sandbox = self.docker_sandbox or DockerSandbox(workspace_dir=effective_cwd)
            if not sandbox.is_available():
                return ToolResult(
                    call_id=cid,
                    tool_name="run_command",
                    success=False,
                    output="",
                    error="Docker sandbox requested, but Docker is not installed or Docker daemon is not running.",
                    duration_ms=0.0,
                    metadata={"sandbox": "docker", "status": "unavailable"},
                )

            docker_cmd = sandbox.build_docker_command(command, env=env)
            try:
                proc = subprocess.run(
                    docker_cmd,
                    capture_output=True,
                    text=True,
                    timeout=timeout_seconds,
                    errors="replace",
                )
                duration_ms = (time.perf_counter() - start_time) * 1000.0

                raw_output = proc.stdout
                if proc.stderr:
                    raw_output = f"{raw_output}\n[STDERR]\n{proc.stderr}" if raw_output else proc.stderr

                formatted = format_observation(raw_output, max_lines=max_lines, max_bytes=max_bytes)
                is_success = (proc.returncode == 0)

                return ToolResult(
                    call_id=cid,
                    tool_name="run_command",
                    success=is_success,
                    output=formatted,
                    error=None if is_success else f"Container exit code {proc.returncode}",
                    duration_ms=duration_ms,
                    metadata={
                        "command": command,
                        "exit_code": proc.returncode,
                        "sandbox": "docker",
                        "image": sandbox.image,
                    },
                )
            except subprocess.TimeoutExpired as e:
                duration_ms = (time.perf_counter() - start_time) * 1000.0
                return ToolResult(
                    call_id=cid,
                    tool_name="run_command",
                    success=False,
                    output="[Docker container execution timed out]",
                    error=f"Container execution timed out after {timeout_seconds} seconds",
                    duration_ms=duration_ms,
                    metadata={"command": command, "sandbox": "docker"},
                )
            except Exception as e:
                duration_ms = (time.perf_counter() - start_time) * 1000.0
                return ToolResult(
                    call_id=cid,
                    tool_name="run_command",
                    success=False,
                    output="",
                    error=f"Docker invocation error: {str(e)}",
                    duration_ms=duration_ms,
                    metadata={"command": command, "sandbox": "docker"},
                )

        # Standard Host Execution
        merged_env = os.environ.copy()
        if env:
            merged_env.update(env)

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
                    "sandbox": "native",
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
                    "sandbox": "native",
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
                metadata={"command": command, "cwd": effective_cwd, "sandbox": "native"},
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
