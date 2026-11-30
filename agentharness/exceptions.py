"""Structured exceptions for agentharness."""

from typing import Optional, Dict, Any


class HarnessError(Exception):
    """Base exception for all agentharness errors."""
    pass


class PathTraversalError(HarnessError):
    """Raised when an action attempts to access a path outside the workspace root."""
    def __init__(self, path: str, workspace_root: str):
        super().__init__(f"Security violation: path '{path}' escapes workspace boundary '{workspace_root}'.")
        self.path = path
        self.workspace_root = workspace_root


class FileOperationError(HarnessError):
    """Base exception for file manipulation failures."""
    pass


class TargetNotFoundError(FileOperationError):
    """Raised when target string to replace is not found in the file."""
    def __init__(self, target: str, path: str):
        super().__init__(f"Target string not found in '{path}'. Target preview: '{target[:80]}...'")
        self.target = target
        self.path = path


class AmbiguousTargetError(FileOperationError):
    """Raised when target string appears multiple times but unique replacement is required."""
    def __init__(self, target: str, path: str, count: int):
        super().__init__(f"Target string found {count} times in '{path}'. Must match exactly once.")
        self.target = target
        self.path = path
        self.count = count


class CommandExecutionError(HarnessError):
    """Raised when a commanded subprocess execution fails."""
    def __init__(self, command: str, exit_code: int, stderr: str):
        super().__init__(f"Command '{command}' exited with code {exit_code}: {stderr[:120]}")
        self.command = command
        self.exit_code = exit_code
        self.stderr = stderr


class CommandTimeoutError(HarnessError):
    """Raised when a command exceeds its allotted execution deadline."""
    def __init__(self, command: str, timeout_seconds: float):
        super().__init__(f"Command '{command}' exceeded execution timeout of {timeout_seconds}s.")
        self.command = command
        self.timeout_seconds = timeout_seconds
