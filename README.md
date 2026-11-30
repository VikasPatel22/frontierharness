# agentharness

[![PyPI Version](https://img.shields.io/badge/pypi-v0.1.0-blue.svg)](https://pypi.org/project/agentharness/)
[![Python](https://img.shields.io/badge/python-3.10%2B-brightgreen.svg)](https://python.org)
[![License](https://img.shields.io/badge/license-MIT-purple.svg)](LICENSE)
[![Dependencies](https://img.shields.io/badge/dependencies-zero-success.svg)](#)

**agentharness** is an industry-grade, zero-dependency core tool execution and safety engine for autonomous AI agents. Designed to power frontier agent harnesses like Antigravity and Claude Code, it handles all filesystem boundaries, surgical file edits, process supervision, output sanitization, and safety governor hooks with sub-millisecond precision.

---

## Key Capabilities

1. **Path Traversal Protection**: Enforces strict workspace root boundaries, preventing unauthorized path escapes and unauthorized system access.
2. **Surgical Diff Engine**: Replaces exact character sequences rather than rewriting entire files, preventing hallucinated line drifts and syntax corruption.
3. **Subprocess Supervision**: Enforces deterministic timeouts, ANSI escape stripping, and background task lifecycle management.
4. **Context Window Protection**: Automatically bounds observation outputs (head + tail preservation) to prevent prompt blowout.
5. **Zero External Dependencies**: Built entirely with the Python 3.10+ standard library.
6. **Extensible Architecture**: Built-in optional hooks for `loopcircuit` (anti-thrashing governor) and `groundanchor` (factual verification).

---

## Installation

```bash
pip install agentharness
```

Optional safety integrations:
```bash
pip install "agentharness[all]"
```

---

## Quickstart

```python
from agentharness import ToolEngine

# Initialize engine bounded to your workspace
engine = ToolEngine(workspace_roots=["./workspace"])

# 1. Atomic write
engine.execute("write_file", {
    "path": "./workspace/main.py",
    "content": "def calculate():\n    return 100\n",
    "overwrite": True,
})

# 2. Surgical exact-match edit
engine.execute("edit_file", {
    "path": "./workspace/main.py",
    "target": "return 100",
    "replacement": "return 200",
})

# 3. Bounded slice read
result = engine.execute("read_file", {
    "path": "./workspace/main.py",
    "start_line": 1,
    "end_line": 2,
})
print(result.output)

# 4. Supervised command execution
cmd_result = engine.execute("run_command", {
    "command": "python ./workspace/main.py",
    "timeout_seconds": 10.0,
})
print("Exit code:", cmd_result.metadata.get("exit_code"))
```

---

## Empirical Benchmarks

Benchmarks measured on Windows 11 / Python 3.11 over 500 iterations:

| Operation | Metric | Latency |
| :--- | :--- | :--- |
| `read_file` (windowed slice) | P50 | ~1.0 ms |
| `write_file` (atomic commit) | P50 | ~2.1 ms |
| `edit_file` (surgical diff) | P50 | ~10.1 ms |
| Overhead / Dispatch | P50 | < 0.05 ms |

Run benchmarks locally:
```bash
python -m agentharness benchmark
```

---

## Author & License

Authored by **Vikas Patel** ([builtbyvikas.pages.dev](https://builtbyvikas.pages.dev)).  
Licensed under the MIT License.
