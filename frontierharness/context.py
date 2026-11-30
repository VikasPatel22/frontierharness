"""Context protection, observation formatting, and ANSI stripping for LLM safety."""

from __future__ import annotations
import re
from typing import Tuple

# Standard regex for ANSI escape sequences
_ANSI_ESCAPE_PATTERN = re.compile(
    r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])"
)


def strip_ansi(text: str) -> str:
    """Remove ANSI color codes and terminal control sequences from text."""
    if not text:
        return ""
    return _ANSI_ESCAPE_PATTERN.sub("", text)


def truncate_lines(
    text: str,
    max_lines: int = 400,
    head_lines: int = 100,
    tail_lines: int = 100,
) -> Tuple[str, bool]:
    """
    Truncate text preserving the top head_lines and bottom tail_lines.
    
    Returns:
        (truncated_text, was_truncated)
    """
    if not text:
        return "", False

    lines = text.splitlines(keepends=True)
    total_lines = len(lines)

    if total_lines <= max_lines:
        return text, False

    head = lines[:head_lines]
    tail = lines[-tail_lines:] if tail_lines > 0 else []
    truncated_count = total_lines - (head_lines + tail_lines)

    marker = f"\n[... truncated {truncated_count} lines to protect agent context ...]\n"
    result = "".join(head) + marker + "".join(tail)
    return result, True


def truncate_bytes(text: str, max_bytes: int = 65536) -> Tuple[str, bool]:
    """
    Truncate text at max_bytes without splitting multi-byte UTF-8 sequences.
    
    Returns:
        (truncated_text, was_truncated)
    """
    if not text:
        return "", False

    encoded = text.encode("utf-8", errors="replace")
    if len(encoded) <= max_bytes:
        return text, False

    sliced = encoded[:max_bytes]
    decoded = sliced.decode("utf-8", errors="ignore")
    marker = f"\n[... truncated output exceeding {max_bytes} bytes ...]"
    return decoded + marker, True


def format_observation(
    content: str,
    max_lines: int = 400,
    head_lines: int = 100,
    tail_lines: int = 100,
    max_bytes: int = 65536,
) -> str:
    """Sanitize and boundedly truncate tool execution output for LLM consumption."""
    cleaned = strip_ansi(content)
    line_truncated, _ = truncate_lines(cleaned, max_lines=max_lines, head_lines=head_lines, tail_lines=tail_lines)
    byte_truncated, _ = truncate_bytes(line_truncated, max_bytes=max_bytes)
    return byte_truncated
