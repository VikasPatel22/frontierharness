"""Session persistence, smart context compaction, and token budgeting."""

from __future__ import annotations
import os
import json
import time
import uuid
from pathlib import Path
from dataclasses import dataclass, field, asdict
from typing import List, Dict, Any, Optional, Tuple


@dataclass
class SessionEvent:
    """Single discrete event in an agent session trace."""
    event_type: str  # "user_prompt", "plan_step", "tool_call", "tool_result", "agent_reply", "compaction"
    content: Dict[str, Any]
    event_id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> SessionEvent:
        return cls(
            event_type=data["event_type"],
            content=data.get("content", {}),
            event_id=data.get("event_id", str(uuid.uuid4())[:8]),
            timestamp=data.get("timestamp", time.time()),
        )


@dataclass
class TokenBudget:
    """Tracks estimated token consumption and cost heuristics."""
    input_tokens: int = 0
    output_tokens: int = 0
    max_context_tokens: int = 128000
    compaction_threshold: float = 0.75  # Compact when reaching 75% capacity

    @staticmethod
    def estimate_tokens(text: str) -> int:
        """Lightweight standard token estimator (~4 chars per token)."""
        if not text:
            return 0
        return max(1, len(text) // 4)

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    def needs_compaction(self) -> bool:
        return self.total_tokens >= (self.max_context_tokens * self.compaction_threshold)


class SessionManager:
    """
    Manages persistent session traces and long-horizon context compaction.
    
    Persists events incrementally to .harness/sessions/<session_id>.jsonl,
    enabling session replay, recovery, and seamless context window compaction.
    """

    def __init__(
        self,
        session_id: Optional[str] = None,
        storage_dir: Optional[Union[str, Path]] = None,
        max_context_tokens: int = 128000,
    ):
        self.session_id = session_id or f"sess_{uuid.uuid4().hex[:10]}"
        base_dir = Path(storage_dir) if storage_dir else Path.cwd() / ".harness" / "sessions"
        self.storage_path = base_dir / f"{self.session_id}.jsonl"
        self.budget = TokenBudget(max_context_tokens=max_context_tokens)
        self.events: List[SessionEvent] = []
        self.modified_files: List[str] = []
        self._ensure_storage()

    def _ensure_storage(self) -> None:
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)

    def append_event(self, event_type: str, content: Dict[str, Any]) -> SessionEvent:
        """Record an event in memory and stream it to the persistent JSONL file."""
        event = SessionEvent(event_type=event_type, content=content)
        self.events.append(event)

        # Track token usage estimate
        content_str = json.dumps(content)
        tokens = self.budget.estimate_tokens(content_str)
        if event_type in ("tool_result", "user_prompt"):
            self.budget.input_tokens += tokens
        else:
            self.budget.output_tokens += tokens

        # Track file changes
        if event_type == "tool_result" and content.get("tool_name") in ("edit_file", "write_file"):
            target_path = content.get("metadata", {}).get("path") or content.get("args", {}).get("path")
            if target_path and target_path not in self.modified_files:
                self.modified_files.append(str(target_path))

        # Append to JSONL disk storage
        with open(self.storage_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(event.to_dict()) + "\n")

        return event

    def compact(self, keep_recent_turns: int = 4) -> int:
        """
        Compact historical tool outputs into concise state summaries.
        Preserves original user goals, modified file lists, and recent turns.
        Returns the number of events compacted.
        """
        if len(self.events) <= keep_recent_turns * 2:
            return 0

        compacted_count = 0
        preserved_recent = self.events[-keep_recent_turns * 2:]
        older_events = self.events[:-keep_recent_turns * 2]

        new_events: List[SessionEvent] = []

        # Summarize older events
        for ev in older_events:
            if ev.event_type == "tool_result":
                tool_name = ev.content.get("tool_name", "unknown")
                success = ev.content.get("success", False)
                summary_content = {
                    "tool_name": tool_name,
                    "status": "success" if success else "failed",
                    "note": f"[Compacted historical output from {tool_name}]",
                }
                new_events.append(SessionEvent(
                    event_type="compacted_tool_result",
                    content=summary_content,
                    timestamp=ev.timestamp,
                ))
                compacted_count += 1
            else:
                new_events.append(ev)

        # Reconstruct events
        self.events = new_events + preserved_recent

        # Record a compaction checkpoint event
        compaction_summary = {
            "compacted_events": compacted_count,
            "modified_files": list(self.modified_files),
            "remaining_events": len(self.events),
        }
        self.append_event("compaction_checkpoint", compaction_summary)

        # Recalculate token budget
        total_chars = sum(len(json.dumps(e.content)) for e in self.events)
        self.budget.input_tokens = total_chars // 4
        return compacted_count

    def export_messages(self) -> List[Dict[str, Any]]:
        """Export session events formatted for standard LLM chat completion API."""
        messages: List[Dict[str, Any]] = []
        for ev in self.events:
            if ev.event_type == "user_prompt":
                messages.append({"role": "user", "content": ev.content.get("prompt", "")})
            elif ev.event_type == "agent_reply":
                messages.append({"role": "assistant", "content": ev.content.get("text", "")})
            elif ev.event_type == "tool_call":
                messages.append({
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [{
                        "id": ev.content.get("call_id", ""),
                        "type": "function",
                        "function": {
                            "name": ev.content.get("name", ""),
                            "arguments": json.dumps(ev.content.get("args", {})),
                        },
                    }],
                })
            elif ev.event_type in ("tool_result", "compacted_tool_result"):
                messages.append({
                    "role": "tool",
                    "tool_call_id": ev.content.get("call_id", "historical"),
                    "content": ev.content.get("output", "") or ev.content.get("note", ""),
                })
        return messages

    @classmethod
    def load(cls, session_id: str, storage_dir: Optional[Union[str, Path]] = None) -> SessionManager:
        """Reconstruct a SessionManager from an existing .jsonl session trace."""
        mgr = cls(session_id=session_id, storage_dir=storage_dir)
        if not mgr.storage_path.exists():
            raise FileNotFoundError(f"Session trace not found: {mgr.storage_path}")

        mgr.events.clear()
        with open(mgr.storage_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    event_dict = json.loads(line)
                    mgr.events.append(SessionEvent.from_dict(event_dict))

        return mgr
