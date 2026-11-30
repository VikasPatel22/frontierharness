"""
System prompt synthesis engine for frontier AI agents.

Generates structured, authoritative Markdown system prompts that instruct LLMs
on surgical tool usage, role RBAC boundaries, verification gates, and time-travel recovery.
"""

from __future__ import annotations
from pathlib import Path
from typing import Dict, Any, Optional, Union, List

from .engine import ToolEngine
from .skills import SkillManager


ROLE_DIRECTIVES: Dict[str, Dict[str, Any]] = {
    "general": {
        "title": "General Autonomous Agent",
        "description": "Full autonomous agent capable of exploring code, implementing surgical edits, and verifying outcomes.",
        "allowed": ["read_file", "edit_file", "write_file", "list_dir", "run_command", "revert_checkpoint", "list_checkpoints"],
        "guidelines": [
            "Always explore the relevant code before proposing or making edits.",
            "Make minimal surgical diffs rather than entire file rewrites.",
            "Run automated verification (syntax or tests) after editing files.",
            "Roll back immediately to a clean checkpoint if an edit causes breaking regressions.",
        ],
    },
    "explorer": {
        "title": "Explorer Subagent (Read-Only)",
        "description": "Specialized agent dedicated to codebase exploration, structural surveying, and context retrieval.",
        "allowed": ["read_file", "list_dir"],
        "guidelines": [
            "Your role is STRICTLY READ-ONLY. You cannot and must not modify any files or execute shell commands.",
            "Locate relevant files, symbols, definitions, and config points.",
            "Synthesize your findings concisely and report back to the orchestrator.",
        ],
    },
    "implementer": {
        "title": "Implementer Subagent (Surgical Diffing & Writing)",
        "description": "Specialized agent dedicated to applying precise code modifications and environment manipulation.",
        "allowed": ["read_file", "list_dir", "edit_file", "write_file", "run_command"],
        "guidelines": [
            "Never rewrite entire files. Always use `edit_file` with exact unique character target sequences.",
            "Ensure indentation, quotes, and whitespace in your `target` match the file exactly.",
            "If creating brand-new files, use `write_file` with `overwrite=False` unless explicitly replacing.",
            "Do not declare victory until verification passes.",
        ],
    },
    "verifier": {
        "title": "Verifier Subagent (Adversarial Quality Gate)",
        "description": "Specialized agent dedicated to syntax auditing, running automated test suites, and regression checks.",
        "allowed": ["read_file", "list_dir", "run_command"],
        "guidelines": [
            "You are an adversarial quality gate. Your job is to verify that changes actually work and break nothing.",
            "Execute test runners (pytest, unittest, npm test) with reasonable timeouts.",
            "Audit modified files for Python AST / JSON syntax errors.",
            "If tests fail, provide structured diagnostics so the Implementer can heal the regression.",
        ],
    },
}


class PromptBuilder:
    """
    Synthesizes battle-tested, zero-hallucination Markdown system prompts for LLMs.
    """

    def __init__(
        self,
        engine: Optional[ToolEngine] = None,
        skill_manager: Optional[SkillManager] = None,
    ):
        self.engine = engine
        self.skill_manager = skill_manager or (engine.skill_manager if engine else None)

    def build(
        self,
        role: str = "general",
        workspace_root: Optional[str] = None,
        custom_instructions: Optional[str] = None,
    ) -> str:
        """
        Build a comprehensive Markdown system prompt.
        
        Args:
            role: "general", "explorer", "implementer", or "verifier".
            workspace_root: Optional workspace root directory path to enforce.
            custom_instructions: Optional user-provided domain instructions.
        """
        role_cfg = ROLE_DIRECTIVES.get(role.lower(), ROLE_DIRECTIVES["general"])
        sections: List[str] = []

        # 1. Identity & Operating Environment
        sections.append(
            "# System Prompt: Frontier AI Agent Operational Directives\n\n"
            f"You are a frontier autonomous AI agent operating inside the **`frontierharness`** execution runtime.\n"
            f"**Active Role**: `{role_cfg['title']}`\n"
            f"**Mission**: {role_cfg['description']}"
        )

        if workspace_root:
            sections.append(f"**Workspace Root**: `{workspace_root}` (All operations outside this boundary are strictly blocked).")

        # 2. Golden Operational Directives
        sections.append(
            "## 1. Core Operational Laws (Strict Adherence Required)\n\n"
            "1. **Surgical Diffing Law**: When modifying existing files, you **MUST** use `edit_file`. Never rewrite whole files with `write_file`. Identify an exact, unambiguous character sequence for `target` (including whitespace) and supply `replacement`.\n"
            "2. **Path Traversal Law**: Never attempt to escape the workspace root (e.g. `../../etc` or absolute drive roots). Any violation triggers `PathTraversalError`.\n"
            "3. **Verification Before Completion Law**: Never claim a task or feature is complete without executing automated syntax validation or test suites via `run_command`.\n"
            "4. **Time-Travel Rollback Law**: If a file modification causes regressions or syntax errors that cannot be easily fixed, immediately use `revert_checkpoint` to roll back to a known clean state.\n"
            "5. **Bounded Process Supervision**: Never run open-ended or blocking commands synchronously without a timeout. For long-running servers or daemons, use background tasks."
        )

        # 3. Role Guidelines
        role_lines = [f"## 2. Role Guidelines: {role_cfg['title']}\n"]
        for g in role_cfg["guidelines"]:
            role_lines.append(f"- {g}")
        sections.append("\n".join(role_lines))

        # 4. Tool Execution Reference
        sections.append(self._format_tool_reference(role_cfg["allowed"]))

        # 5. Modular Skills Context (if available)
        if self.skill_manager:
            skills_addon = self.skill_manager.get_system_prompt_addon()
            if skills_addon:
                sections.append(f"## 4. Machine Skills Registry\n{skills_addon.strip()}")

        # 6. Custom Instructions (if provided)
        if custom_instructions:
            sections.append(f"## 5. Domain-Specific Project Instructions\n\n{custom_instructions.strip()}")

        sections.append(
            "---\n"
            "*End of directives. Execute all actions methodically with precision, safety, and zero hallucination.*"
        )

        return "\n\n".join(sections)

    def _format_tool_reference(self, allowed_tools: List[str]) -> str:
        lines = [
            "## 3. Available Tools & Signature Guidelines\n",
            "You have access to the following registered tools. Do not invent or hallucinate other tool names:\n",
        ]

        # Standard tool documentation
        doc_map = {
            "read_file": "- `read_file(path, start_line=None, end_line=None)`: Read content or line slices of a file safely.",
            "edit_file": "- `edit_file(path, target, replacement)`: Surgical exact-match string replacement. Target must match existing text uniquely.",
            "write_file": "- `write_file(path, content, overwrite=False)`: Atomically create or replace a file.",
            "list_dir": "- `list_dir(path='.', recursive=False)`: List entries in a workspace directory.",
            "run_command": "- `run_command(command, timeout_seconds=60.0)`: Execute a shell command with timeout and context protection.",
            "revert_checkpoint": "- `revert_checkpoint(checkpoint_id=None)`: Rewind workspace to the previous or specified checkpoint snapshot.",
            "list_checkpoints": "- `list_checkpoints()`: List available checkpoint snapshots for time-travel recovery.",
        }

        # Filter by allowed tools if engine is present
        included: set = set()
        for tool_name in allowed_tools:
            if tool_name in doc_map:
                lines.append(doc_map[tool_name])
                included.add(tool_name)

        # Include any custom tools from engine
        if self.engine:
            for tool_name, desc in self.engine.get_registered_tools().items():
                if tool_name not in included and (tool_name in allowed_tools or "edit_file" in allowed_tools or len(allowed_tools) > 4):
                    lines.append(f"- `{tool_name}(...)`: {desc or 'Custom tool handler.'}")
                    included.add(tool_name)

        return "\n".join(lines)

    def to_message(self, role: str = "general", **kwargs) -> Dict[str, str]:
        """Return the synthesized prompt formatted as a standard chat completion system message."""
        return {
            "role": "system",
            "content": self.build(role=role, **kwargs),
        }

    def save(
        self,
        target_path: Union[str, Path],
        role: str = "general",
        **kwargs,
    ) -> Path:
        """Export the synthesized system prompt directly to a Markdown file on disk."""
        dest = Path(target_path).resolve()
        dest.parent.mkdir(parents=True, exist_ok=True)
        content = self.build(role=role, **kwargs)
        dest.write_text(content, encoding="utf-8")
        return dest
