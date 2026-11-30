"""Unified tool execution engine with sandboxing, telemetry, and governor hooks."""

from __future__ import annotations
import time
import uuid
import traceback
from pathlib import Path
from typing import (
    Sequence,
    Union,
    Dict,
    Any,
    Callable,
    Optional,
    List,
)

from .types import ToolCall, ToolResult, ExecutionMetrics
from .filesystem import SafeFilesystem
from .process import SubprocessManager
from .exceptions import HarnessError

# Optional integrations with loopcircuit and groundanchor
try:
    import loopcircuit
    _HAS_LOOPCIRCUIT = True
except ImportError:
    loopcircuit = None
    _HAS_LOOPCIRCUIT = False

try:
    import groundanchor
    _HAS_GROUNDANCHOR = True
except ImportError:
    groundanchor = None
    _HAS_GROUNDANCHOR = False


class ToolEngine:
    """
    Production-grade agent harness execution engine.
    
    Orchestrates filesystem isolation, process supervision, context protection,
    and optional safety circuit breakers.
    """

    def __init__(
        self,
        workspace_roots: Optional[Sequence[Union[str, Path]]] = None,
        default_cwd: Optional[str] = None,
        enable_loop_governor: bool = False,
        enable_grounding: bool = False,
        approval_gate: Optional[Any] = None,
        checkpoint_manager: Optional[Any] = None,
        skill_manager: Optional[Any] = None,
    ):
        roots = workspace_roots or [Path.cwd()]
        self.fs = SafeFilesystem(workspace_roots=roots)
        self.proc = SubprocessManager(default_cwd=default_cwd)
        self.metrics = ExecutionMetrics()
        self.approval_gate = approval_gate
        self.checkpoint_manager = checkpoint_manager
        self.skill_manager = skill_manager
        
        self._custom_tools: Dict[str, Callable[..., Any]] = {}
        self._tool_descriptions: Dict[str, str] = {}
        self._history: List[ToolResult] = []

        # Optional loop governor
        self.loop_governor = None
        if enable_loop_governor and _HAS_LOOPCIRCUIT:
            self.loop_governor = loopcircuit.CircuitBreaker()

        # Optional groundanchor
        self.grounding_verifier = None
        if enable_grounding and _HAS_GROUNDANCHOR:
            self.grounding_verifier = groundanchor.Verifier()

        # Register standard built-in tools
        self._register_builtins()

        # Register skill scripts if skill manager provided
        if self.skill_manager:
            try:
                self.skill_manager.register_tools_to_engine(self)
            except Exception:
                pass

    def _register_builtins(self) -> None:
        self.register_tool(
            "read_file",
            self._tool_read_file,
            "Read slice of a file bounded by lines or bytes.",
        )
        self.register_tool(
            "edit_file",
            self._tool_edit_file,
            "Perform exact-match surgical string replacement.",
        )
        self.register_tool(
            "write_file",
            self._tool_write_file,
            "Create or overwrite a file with atomic commit.",
        )
        self.register_tool(
            "list_dir",
            self._tool_list_dir,
            "List entries in a validated workspace directory.",
        )
        self.register_tool(
            "run_command",
            self._tool_run_command,
            "Execute shell command with timeout and context truncation.",
        )
        self.register_tool(
            "start_background",
            self._tool_start_background,
            "Start non-blocking background command task.",
        )
        self.register_tool(
            "get_task_status",
            self._tool_get_task_status,
            "Get status and exit code of a background task.",
        )
        self.register_tool(
            "kill_task",
            self._tool_kill_task,
            "Terminate a running background task.",
        )
        self.register_tool(
            "list_tasks",
            self._tool_list_tasks,
            "List all active and completed background tasks.",
        )
        self.register_tool(
            "revert_checkpoint",
            self._tool_revert_checkpoint,
            "Rewind files to previous checkpoint.",
        )
        self.register_tool(
            "list_checkpoints",
            self._tool_list_checkpoints,
            "List all available state checkpoints.",
        )

    def register_tool(
        self,
        name: str,
        handler: Callable[..., Any],
        description: str = "",
    ) -> None:
        """Register a new or custom tool handler."""
        self._custom_tools[name] = handler
        self._tool_descriptions[name] = description

    def get_registered_tools(self) -> Dict[str, str]:
        """Return dict of all registered tool names and descriptions."""
        return dict(self._tool_descriptions)

    def list_tools(self) -> List[str]:
        """Return list of all registered tool names."""
        return list(self._custom_tools.keys())

    def execute(self, tool_name: str, args: Optional[Dict[str, Any]] = None, call_id: Optional[str] = None) -> ToolResult:
        """
        Execute a registered tool by name with arguments and telemetry tracking.
        """
        args = args or {}
        cid = call_id or str(uuid.uuid4())[:8]

        # Check loop circuit breaker if configured
        if self.loop_governor:
            step_fingerprint = f"{tool_name}:{sorted(args.items())}"
            try:
                allowed = self.loop_governor.record_step(step_fingerprint)
                if not allowed:
                    res = ToolResult(
                        call_id=cid,
                        tool_name=tool_name,
                        success=False,
                        output="",
                        error="Action aborted: loop-governor circuit breaker tripped due to repetitive thrashing.",
                        duration_ms=0.0,
                    )
                    self.metrics.record(0.0, False)
                    self._history.append(res)
                    return res
            except Exception:
                pass

        handler = self._custom_tools.get(tool_name)
        if not handler:
            res = ToolResult(
                call_id=cid,
                tool_name=tool_name,
                success=False,
                output="",
                error=f"Unrecognized tool '{tool_name}'. Available: {list(self._custom_tools.keys())}",
                duration_ms=0.0,
            )
            self.metrics.record(0.0, False)
            self._history.append(res)
            return res

        start_time = time.perf_counter()
        try:
            raw_result = handler(**args)
            duration_ms = (time.perf_counter() - start_time) * 1000.0

            if isinstance(raw_result, ToolResult):
                result = raw_result
                result.duration_ms = duration_ms
            else:
                result = ToolResult(
                    call_id=cid,
                    tool_name=tool_name,
                    success=True,
                    output=str(raw_result),
                    duration_ms=duration_ms,
                )

            self.metrics.record(duration_ms, result.success)
            self._history.append(result)
            return result

        except HarnessError as e:
            duration_ms = (time.perf_counter() - start_time) * 1000.0
            res = ToolResult(
                call_id=cid,
                tool_name=tool_name,
                success=False,
                output="",
                error=str(e),
                duration_ms=duration_ms,
                metadata={"exception": type(e).__name__},
            )
            self.metrics.record(duration_ms, False)
            self._history.append(res)
            return res

        except Exception as e:
            duration_ms = (time.perf_counter() - start_time) * 1000.0
            res = ToolResult(
                call_id=cid,
                tool_name=tool_name,
                success=False,
                output="",
                error=f"Unexpected {type(e).__name__}: {str(e)}\n{traceback.format_exc(limit=3)}",
                duration_ms=duration_ms,
                metadata={"exception": type(e).__name__},
            )
            self.metrics.record(duration_ms, False)
            self._history.append(res)
            return res

    def get_history(self) -> List[ToolResult]:
        """Return the execution history of tool results."""
        return list(self._history)

    # --- Built-in tool handlers ---

    def _tool_read_file(
        self,
        path: str,
        start_line: Optional[int] = None,
        end_line: Optional[int] = None,
        byte_offset: int = 0,
        max_bytes: int = 65536,
    ) -> str:
        span = self.fs.read_file(
            path,
            start_line=start_line,
            end_line=end_line,
            byte_offset=byte_offset,
            max_bytes=max_bytes,
        )
        return span.content

    def _tool_edit_file(
        self,
        path: str,
        target: str,
        replacement: str,
        require_unique: bool = True,
    ) -> str:
        if self.checkpoint_manager:
            try:
                self.checkpoint_manager.record_pre_mutation(path)
            except Exception:
                pass

        if self.approval_gate:
            try:
                span = self.fs.read_file(path)
                old_content = span.content
                new_content = old_content.replace(target, replacement, 1)
                approved = self.approval_gate.request_file_edit(
                    file_path=path,
                    old_content=old_content,
                    new_content=new_content,
                    reason="Surgical string edit",
                )
                if not approved:
                    raise HarnessError(f"Edit on '{path}' rejected by user.")
            except HarnessError:
                raise
            except Exception:
                pass

        count = self.fs.edit_file(
            path,
            target=target,
            replacement=replacement,
            require_unique=require_unique,
        )
        return f"Successfully replaced {count} occurrence(s) in '{path}'."

    def _tool_write_file(
        self,
        path: str,
        content: str,
        overwrite: bool = False,
        append: bool = False,
    ) -> str:
        if self.checkpoint_manager:
            try:
                self.checkpoint_manager.record_pre_mutation(path)
            except Exception:
                pass

        if self.approval_gate:
            try:
                p = Path(path)
                old_content = self.fs.read_file(path).content if p.exists() else ""
                approved = self.approval_gate.request_file_edit(
                    file_path=path,
                    old_content=old_content,
                    new_content=content,
                    reason="Write file content",
                )
                if not approved:
                    raise HarnessError(f"Write on '{path}' rejected by user.")
            except HarnessError:
                raise
            except Exception:
                pass

        bytes_written = self.fs.write_file(
            path,
            content=content,
            overwrite=overwrite,
            append=append,
        )
        return f"Successfully wrote {bytes_written} bytes to '{path}'."

    def _tool_list_dir(
        self,
        path: str = ".",
        recursive: bool = False,
        max_entries: int = 1000,
    ) -> List[Dict[str, Any]]:
        return self.fs.list_dir(
            path=path,
            recursive=recursive,
            max_entries=max_entries,
        )

    def _tool_run_command(
        self,
        command: str,
        cwd: Optional[str] = None,
        timeout_seconds: float = 30.0,
        max_lines: int = 400,
        max_bytes: int = 65536,
    ) -> ToolResult:
        if self.approval_gate:
            approved = self.approval_gate.request_command(command=command, cwd=cwd)
            if not approved:
                return ToolResult(
                    call_id="cmd_rejected",
                    tool_name="run_command",
                    success=False,
                    output="",
                    error=f"Command '{command}' rejected by user.",
                )

        return self.proc.run_command(
            command=command,
            cwd=cwd,
            timeout_seconds=timeout_seconds,
            max_lines=max_lines,
            max_bytes=max_bytes,
        )

    def _tool_start_background(self, command: str, cwd: Optional[str] = None) -> Dict[str, Any]:
        handle = self.proc.start_background(command=command, cwd=cwd)
        return handle.to_dict()

    def _tool_get_task_status(self, task_id: str) -> Optional[Dict[str, Any]]:
        handle = self.proc.get_task_status(task_id)
        return handle.to_dict() if handle else None

    def _tool_kill_task(self, task_id: str) -> bool:
        return self.proc.kill_task(task_id)

    def _tool_list_tasks(self) -> List[Dict[str, Any]]:
        return [t.to_dict() for t in self.proc.list_tasks()]

    def _tool_revert_checkpoint(self, checkpoint_id: Optional[str] = None) -> Dict[str, Any]:
        if not self.checkpoint_manager:
            return {"success": False, "error": "No checkpoint manager configured."}
        return self.checkpoint_manager.revert(checkpoint_id=checkpoint_id)

    def _tool_list_checkpoints(self) -> List[Dict[str, Any]]:
        if not self.checkpoint_manager:
            return []
        return self.checkpoint_manager.list_checkpoints()
