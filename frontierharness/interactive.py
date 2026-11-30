"""Interactive terminal interface, colorized diff viewer, and approval gates."""

from __future__ import annotations
import sys
import os
import difflib
from typing import List, Dict, Any, Optional, TextIO

# ANSI Escape Codes for Terminal UI
BOLD = "\033[1m"
DIM = "\033[2m"
GREEN = "\033[32m"
RED = "\033[31m"
YELLOW = "\033[33m"
CYAN = "\033[36m"
MAGENTA = "\033[35m"
RESET = "\033[0m"


class DiffViewer:
    """Computes, formats, and renders line-by-line unified diffs with color highlighting."""

    @staticmethod
    def compute_diff(
        old_text: str,
        new_text: str,
        file_path: str = "file",
        context_lines: int = 3,
    ) -> Dict[str, Any]:
        """Compute line additions, deletions, and unified diff output."""
        old_lines = old_text.splitlines(keepends=True)
        new_lines = new_text.splitlines(keepends=True)

        diff = list(difflib.unified_diff(
            old_lines,
            new_lines,
            fromfile=f"a/{file_path}",
            tofile=f"b/{file_path}",
            n=context_lines,
        ))

        additions = 0
        deletions = 0
        for line in diff:
            if line.startswith("+") and not line.startswith("+++"):
                additions += 1
            elif line.startswith("-") and not line.startswith("---"):
                deletions += 1

        return {
            "file_path": file_path,
            "additions": additions,
            "deletions": deletions,
            "diff_lines": diff,
        }

    @staticmethod
    def render_diff(
        diff_info: Dict[str, Any],
        reason: Optional[str] = None,
        out_stream: TextIO = sys.stdout,
    ) -> None:
        """Render the color-coded diff header, changes, and optional reason to the terminal."""
        path = diff_info.get("file_path", "unknown")
        adds = diff_info.get("additions", 0)
        dels = diff_info.get("deletions", 0)
        diff_lines = diff_info.get("diff_lines", [])

        out_stream.write(f"\n{YELLOW}{BOLD}Pending edit{RESET}\n")
        out_stream.write(f"{BOLD}{path}{RESET}  {GREEN}+{adds}{RESET} {RED}-{dels}{RESET}\n")

        line_num = 1
        for line in diff_lines:
            if line.startswith("@@"):
                out_stream.write(f"{CYAN}{line.strip()}{RESET}\n")
            elif line.startswith("+") and not line.startswith("+++"):
                out_stream.write(f" {GREEN}{line_num:3d} + {line[1:].rstrip()}{RESET}\n")
                line_num += 1
            elif line.startswith("-") and not line.startswith("---"):
                out_stream.write(f" {RED}{line_num:3d} - {line[1:].rstrip()}{RESET}\n")
            else:
                out_stream.write(f" {DIM}{line_num:3d}   {line.rstrip()}{RESET}\n")
                line_num += 1

        if reason:
            out_stream.write(f"{DIM}Reason: {reason}{RESET}\n")
        out_stream.flush()


class PlanRenderer:
    """Renders live task execution checklists with status icons, elapsed timers, and counters."""

    @staticmethod
    def render(
        steps: List[Dict[str, Any]],
        current_action: str = "In progress",
        thought_summary: Optional[str] = None,
        out_stream: TextIO = sys.stdout,
    ) -> str:
        """Generate formatted checklist text matching frontier CLI standards."""
        total = len(steps)
        completed = sum(1 for s in steps if s.get("status") == "done")

        lines: List[str] = []

        if thought_summary:
            lines.append(f"{DIM}o Thought: {thought_summary}{RESET}")

        lines.append(f"{BOLD}{completed}/{total} steps · {current_action}{RESET}")

        for i, s in enumerate(steps):
            status = s.get("status", "pending")
            title = s.get("title", "")
            prefix = "L" if i == 0 else " "

            if status == "done":
                lines.append(f"  {prefix} {GREEN}✓{RESET} {DIM}{title}{RESET}")
            elif status == "in_progress":
                lines.append(f"  {prefix} {YELLOW}●{RESET} {BOLD}{title}{RESET}")
            elif status == "failed":
                lines.append(f"  {prefix} {RED}✗{RESET} {BOLD}{RED}{title}{RESET}")
            else:
                lines.append(f"  {prefix} {DIM}○ {title}{RESET}")

        rendered = "\n".join(lines) + "\n"
        out_stream.write(rendered)
        out_stream.flush()
        return rendered


class ApprovalGate:
    """Human-in-the-loop gate requiring explicit confirmation before mutating actions."""

    def __init__(
        self,
        interactive: bool = True,
        always_accept: bool = False,
        in_stream: TextIO = sys.stdin,
        out_stream: TextIO = sys.stdout,
    ):
        self.interactive = interactive
        self.always_accept = always_accept
        self.in_stream = in_stream
        self.out_stream = out_stream

    def request_file_edit(
        self,
        file_path: str,
        old_content: str,
        new_content: str,
        reason: Optional[str] = None,
    ) -> bool:
        """Present line diff and prompt user for confirmation before writing to disk."""
        if not self.interactive or self.always_accept:
            return True

        diff_info = DiffViewer.compute_diff(old_content, new_content, file_path=file_path)
        DiffViewer.render_diff(diff_info, reason=reason, out_stream=self.out_stream)

        prompt = f"\n{BOLD}Accept this file edit?{RESET} [{GREEN}y{RESET}]es / [{RED}n{RESET}]o / [{CYAN}a{RESET}]lways allow: "
        self.out_stream.write(prompt)
        self.out_stream.flush()

        try:
            line = self.in_stream.readline()
            if not line:
                return False
            choice = line.strip().lower()

            if choice in ("y", "yes", ""):
                return True
            elif choice in ("a", "always"):
                self.always_accept = True
                return True
            else:
                return False
        except (KeyboardInterrupt, EOFError):
            return False

    def request_command(
        self,
        command: str,
        cwd: Optional[str] = None,
    ) -> bool:
        """Prompt user for confirmation before executing shell commands."""
        if not self.interactive or self.always_accept:
            return True

        self.out_stream.write(f"\n{YELLOW}{BOLD}Pending command execution{RESET}\n")
        self.out_stream.write(f"{BOLD}$ {command}{RESET}\n")
        if cwd:
            self.out_stream.write(f"{DIM}Directory: {cwd}{RESET}\n")

        prompt = f"{BOLD}Execute command?{RESET} [{GREEN}y{RESET}]es / [{RED}n{RESET}]o / [{CYAN}a{RESET}]lways allow: "
        self.out_stream.write(prompt)
        self.out_stream.flush()

        try:
            line = self.in_stream.readline()
            if not line:
                return False
            choice = line.strip().lower()

            if choice in ("y", "yes", ""):
                return True
            elif choice in ("a", "always"):
                self.always_accept = True
                return True
            else:
                return False
        except (KeyboardInterrupt, EOFError):
            return False
