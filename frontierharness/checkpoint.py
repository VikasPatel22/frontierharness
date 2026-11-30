"""Time-travel checkpointing, workspace state snapshotting, and rewind engine."""

from __future__ import annotations
import os
import shutil
import time
import uuid
import json
from pathlib import Path
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Optional, Any, Union

from .exceptions import HarnessError


@dataclass
class Checkpoint:
    """Snapshot representing a discrete workspace and session state."""
    checkpoint_id: str
    label: str
    timestamp: float = field(default_factory=time.time)
    file_snapshots: Dict[str, str] = field(default_factory=dict)  # path -> original content
    created_files: List[str] = field(default_factory=list)        # files created after checkpoint
    session_event_index: int = 0                                  # index in SessionManager

    def to_dict(self) -> Dict[str, Any]:
        return {
            "checkpoint_id": self.checkpoint_id,
            "label": self.label,
            "timestamp": self.timestamp,
            "file_count": len(self.file_snapshots),
            "created_count": len(self.created_files),
            "session_event_index": self.session_event_index,
        }


class CheckpointManager:
    """
    Manages pre-mutation file snapshots, state rollbacks, and session memory rewinding.
    
    Enables instant undo of failed or unwanted edits, resetting files to their exact
    pre-mutation states and cleaning up newly created files.
    """

    def __init__(
        self,
        storage_dir: Optional[Union[str, Path]] = None,
        session_id: Optional[str] = None,
    ):
        self.session_id = session_id or f"sess_{uuid.uuid4().hex[:8]}"
        base = Path(storage_dir) if storage_dir else Path.cwd() / ".harness" / "checkpoints"
        self.storage_dir = base / self.session_id
        self._checkpoints: List[Checkpoint] = []
        self._active_checkpoint: Optional[Checkpoint] = None
        self._ensure_storage()

    def _ensure_storage(self) -> None:
        self.storage_dir.mkdir(parents=True, exist_ok=True)

    def create_checkpoint(self, label: str, session_event_index: int = 0) -> Checkpoint:
        """Create a new state checkpoint before executing an agent step."""
        cid = f"cp_{len(self._checkpoints) + 1:03d}_{uuid.uuid4().hex[:6]}"
        cp = Checkpoint(
            checkpoint_id=cid,
            label=label,
            timestamp=time.time(),
            session_event_index=session_event_index,
        )
        self._checkpoints.append(cp)
        self._active_checkpoint = cp
        return cp

    def record_pre_mutation(self, file_path: Union[str, Path]) -> None:
        """
        Record the state of a file immediately before it is modified or created.
        If the file exists, saves its current content. If not, marks it as newly created.
        """
        if not self._active_checkpoint:
            self.create_checkpoint("auto_pre_mutation")

        target = Path(file_path).resolve()
        target_str = str(target)

        # If already tracked in current checkpoint, keep the original pre-step version
        if target_str in self._active_checkpoint.file_snapshots or target_str in self._active_checkpoint.created_files:
            return

        if target.exists() and target.is_file():
            try:
                with open(target, "r", encoding="utf-8", errors="replace") as f:
                    content = f.read()
                self._active_checkpoint.file_snapshots[target_str] = content
            except OSError as e:
                raise HarnessError(f"Failed to snapshot '{target}' for checkpoint: {e}") from e
        else:
            # File does not exist yet; will be created by this mutation
            self._active_checkpoint.created_files.append(target_str)

    def revert(self, checkpoint_id: Optional[str] = None) -> Dict[str, Any]:
        """
        Rewind files and created files to the specified checkpoint (or latest if None).
        
        Restores modified files to their original byte contents and deletes newly created files.
        """
        if not self._checkpoints:
            return {
                "success": False,
                "error": "No checkpoints available to revert.",
                "reverted_files": [],
                "deleted_files": [],
            }

        target_cp: Optional[Checkpoint] = None
        target_idx: int = -1

        if checkpoint_id:
            for idx, cp in enumerate(self._checkpoints):
                if cp.checkpoint_id == checkpoint_id or cp.label == checkpoint_id:
                    target_cp = cp
                    target_idx = idx
                    break
            if not target_cp:
                return {
                    "success": False,
                    "error": f"Checkpoint '{checkpoint_id}' not found.",
                    "reverted_files": [],
                    "deleted_files": [],
                }
        else:
            target_cp = self._checkpoints[-1]
            target_idx = len(self._checkpoints) - 1

        reverted_files: List[str] = []
        deleted_files: List[str] = []

        # 1. Restore modified files
        for path_str, original_content in target_cp.file_snapshots.items():
            p = Path(path_str)
            p.parent.mkdir(parents=True, exist_ok=True)
            with open(p, "w", encoding="utf-8") as f:
                f.write(original_content)
            reverted_files.append(path_str)

        # 2. Delete newly created files
        for created_path in target_cp.created_files:
            p = Path(created_path)
            if p.exists() and p.is_file():
                try:
                    p.unlink()
                    deleted_files.append(created_path)
                except OSError:
                    pass

        # Pop reverted checkpoints
        self._checkpoints = self._checkpoints[:target_idx]
        self._active_checkpoint = self._checkpoints[-1] if self._checkpoints else None

        return {
            "success": True,
            "checkpoint_id": target_cp.checkpoint_id,
            "label": target_cp.label,
            "reverted_files": reverted_files,
            "deleted_files": deleted_files,
            "session_event_index": target_cp.session_event_index,
        }

    def list_checkpoints(self) -> List[Dict[str, Any]]:
        """Return list of all registered checkpoints."""
        return [cp.to_dict() for cp in self._checkpoints]
