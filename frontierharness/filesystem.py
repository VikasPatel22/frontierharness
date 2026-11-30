"""Safe filesystem operations with strict path traversal boundaries and surgical diffs."""

from __future__ import annotations
import os
from pathlib import Path
from typing import Sequence, Union, Optional, List, Dict, Any
import tempfile

from .exceptions import (
    PathTraversalError,
    FileOperationError,
    TargetNotFoundError,
    AmbiguousTargetError,
)
from .types import FileSpan


class SafeFilesystem:
    """
    Filesystem manager bounded by workspace roots.
    
    Prevents path traversal attacks, executes character-exact surgical edits,
    and supports windowed line/byte reading with atomic file writes.
    """

    def __init__(self, workspace_roots: Sequence[Union[str, Path]]):
        if not workspace_roots:
            raise ValueError("At least one workspace root must be specified.")
        self.workspace_roots = [Path(root).resolve() for root in workspace_roots]

    def _resolve_and_validate(self, path: Union[str, Path]) -> Path:
        """Resolve a path and verify it resides within at least one workspace root."""
        candidate = Path(path).resolve()
        
        # Check if candidate or any of its ancestors are inside any workspace root
        for root in self.workspace_roots:
            try:
                candidate.relative_to(root)
                return candidate
            except ValueError:
                continue

        roots_str = ", ".join(str(r) for r in self.workspace_roots)
        raise PathTraversalError(str(path), roots_str)

    def read_file(
        self,
        path: Union[str, Path],
        start_line: Optional[int] = None,
        end_line: Optional[int] = None,
        byte_offset: int = 0,
        max_bytes: int = 65536,
    ) -> FileSpan:
        """
        Read a slice of a file bounded by line numbers and byte offsets.
        Line numbers are 1-indexed and inclusive.
        """
        resolved = self._resolve_and_validate(path)
        if not resolved.exists():
            raise FileNotFoundError(f"File not found: '{resolved}'")
        if not resolved.is_file():
            raise FileOperationError(f"Path is not a regular file: '{resolved}'")

        try:
            with open(resolved, "r", encoding="utf-8", errors="replace") as f:
                if byte_offset > 0:
                    f.seek(byte_offset)
                all_lines = f.readlines()
        except OSError as e:
            raise FileOperationError(f"Failed to read '{resolved}': {e}") from e

        total_lines = len(all_lines)
        s_line = max(1, start_line) if start_line is not None else 1
        e_line = min(total_lines, end_line) if end_line is not None else total_lines

        if total_lines == 0:
            return FileSpan(
                path=str(resolved),
                start_line=1,
                end_line=0,
                total_lines=0,
                total_bytes=0,
                content="",
                has_more=False,
            )

        # Slice 1-indexed to 0-indexed
        sliced_lines = all_lines[s_line - 1 : e_line]
        joined = "".join(sliced_lines)
        encoded = joined.encode("utf-8")
        total_bytes = len(encoded)

        has_more = False
        if total_bytes > max_bytes:
            has_more = True
            joined = encoded[:max_bytes].decode("utf-8", errors="ignore")

        return FileSpan(
            path=str(resolved),
            start_line=s_line,
            end_line=min(e_line, s_line + len(sliced_lines) - 1),
            total_lines=total_lines,
            total_bytes=total_bytes,
            content=joined,
            has_more=has_more or (e_line < total_lines),
        )

    def write_file(
        self,
        path: Union[str, Path],
        content: str,
        overwrite: bool = False,
        append: bool = False,
    ) -> int:
        """
        Write content to file atomically.
        
        Returns the number of bytes written.
        """
        resolved = self._resolve_and_validate(path)

        if resolved.exists() and not overwrite and not append:
            raise FileOperationError(f"File already exists and overwrite is False: '{resolved}'")

        resolved.parent.mkdir(parents=True, exist_ok=True)

        if append:
            try:
                with open(resolved, "a", encoding="utf-8") as f:
                    return f.write(content)
            except OSError as e:
                raise FileOperationError(f"Failed to append to '{resolved}': {e}") from e

        # Atomic write via temp file in same directory
        temp_dir = resolved.parent
        fd, temp_path = tempfile.mkstemp(dir=temp_dir, prefix=".tmp_harness_")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                bytes_written = f.write(content)
            os.replace(temp_path, resolved)
            return bytes_written
        except Exception as e:
            if os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except OSError:
                    pass
            raise FileOperationError(f"Failed atomic write to '{resolved}': {e}") from e

    def edit_file(
        self,
        path: Union[str, Path],
        target: str,
        replacement: str,
        require_unique: bool = True,
    ) -> int:
        """
        Surgical exact-match replacement inside a file.
        
        If require_unique is True (default) and target appears more than once,
        raises AmbiguousTargetError.
        
        Returns number of occurrences replaced.
        """
        resolved = self._resolve_and_validate(path)
        if not resolved.exists():
            raise FileNotFoundError(f"File not found: '{resolved}'")

        try:
            with open(resolved, "r", encoding="utf-8") as f:
                content = f.read()
        except OSError as e:
            raise FileOperationError(f"Failed to read '{resolved}': {e}") from e

        count = content.count(target)
        if count == 0:
            raise TargetNotFoundError(target, str(resolved))

        if require_unique and count > 1:
            raise AmbiguousTargetError(target, str(resolved), count)

        new_content = content.replace(target, replacement)
        self.write_file(resolved, new_content, overwrite=True)
        return count

    def list_dir(
        self,
        path: Union[str, Path] = ".",
        recursive: bool = False,
        max_entries: int = 1000,
    ) -> List[Dict[str, Any]]:
        """List files and subdirectories within a validated directory path."""
        resolved = self._resolve_and_validate(path)
        if not resolved.exists() or not resolved.is_dir():
            raise FileOperationError(f"Directory not found: '{resolved}'")

        entries: List[Dict[str, Any]] = []
        iterator = resolved.rglob("*") if recursive else resolved.iterdir()

        count = 0
        for item in iterator:
            if count >= max_entries:
                break
            try:
                stat = item.stat()
                entries.append({
                    "name": item.name,
                    "path": str(item),
                    "is_dir": item.is_dir(),
                    "size": stat.st_size if item.is_file() else 0,
                    "modified": stat.st_mtime,
                })
                count += 1
            except OSError:
                continue

        return entries
