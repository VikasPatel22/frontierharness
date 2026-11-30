import os
import unittest
import tempfile
import time
from pathlib import Path

from frontierharness.engine import ToolEngine
from frontierharness.filesystem import SafeFilesystem
from frontierharness.process import SubprocessManager
from frontierharness.context import strip_ansi, truncate_lines, truncate_bytes, format_observation
from frontierharness.exceptions import (
    PathTraversalError,
    TargetNotFoundError,
    AmbiguousTargetError,
    FileOperationError,
)


class TestSafeFilesystem(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name).resolve()
        self.fs = SafeFilesystem(workspace_roots=[self.root])

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_write_and_read_file(self):
        target_file = self.root / "sample.txt"
        content = "Line 1\nLine 2\nLine 3\nLine 4\nLine 5"
        bytes_written = self.fs.write_file(target_file, content)
        self.assertEqual(bytes_written, len(content))

        # Read line range [2, 4]
        span = self.fs.read_file(target_file, start_line=2, end_line=4)
        self.assertEqual(span.start_line, 2)
        self.assertEqual(span.end_line, 4)
        self.assertEqual(span.total_lines, 5)
        self.assertEqual(span.content, "Line 2\nLine 3\nLine 4\n")

    def test_surgical_edit_file(self):
        target_file = self.root / "code.py"
        self.fs.write_file(target_file, "def foo():\n    return 41\n")
        
        replaced = self.fs.edit_file(target_file, target="return 41", replacement="return 42")
        self.assertEqual(replaced, 1)

        span = self.fs.read_file(target_file)
        self.assertIn("return 42", span.content)

    def test_surgical_edit_ambiguous_fails(self):
        target_file = self.root / "repeat.txt"
        self.fs.write_file(target_file, "apple apple apple")
        with self.assertRaises(AmbiguousTargetError):
            self.fs.edit_file(target_file, target="apple", replacement="orange", require_unique=True)

    def test_surgical_edit_not_found_fails(self):
        target_file = self.root / "item.txt"
        self.fs.write_file(target_file, "banana")
        with self.assertRaises(TargetNotFoundError):
            self.fs.edit_file(target_file, target="pineapple", replacement="orange")

    def test_path_traversal_blocked(self):
        # Attempt to access a file outside the workspace root
        outside_path = self.root.parent / "secret_file.txt"
        with self.assertRaises(PathTraversalError):
            self.fs.read_file(outside_path)

        with self.assertRaises(PathTraversalError):
            self.fs.write_file(outside_path, "malicious write")


class TestContextProtection(unittest.TestCase):
    def test_strip_ansi(self):
        raw = "\x1b[31mRed Alert\x1b[0m normal text"
        cleaned = strip_ansi(raw)
        self.assertEqual(cleaned, "Red Alert normal text")

    def test_truncate_lines(self):
        lines = [f"Row {i}" for i in range(100)]
        text = "\n".join(lines)
        truncated, was_cut = truncate_lines(text, max_lines=20, head_lines=5, tail_lines=5)
        self.assertTrue(was_cut)
        self.assertIn("Row 0", truncated)
        self.assertIn("Row 99", truncated)
        self.assertIn("truncated 90 lines", truncated)

    def test_truncate_bytes(self):
        large_text = "a" * 1000
        truncated, was_cut = truncate_bytes(large_text, max_bytes=200)
        self.assertTrue(was_cut)
        self.assertIn("truncated output exceeding 200 bytes", truncated)


class TestSubprocessManager(unittest.TestCase):
    def setUp(self):
        self.proc = SubprocessManager()

    def test_run_command_success(self):
        res = self.proc.run_command("python -c \"print('harness_ok')\"")
        self.assertTrue(res.success)
        self.assertIn("harness_ok", res.output)

    def test_run_command_timeout(self):
        res = self.proc.run_command("python -c \"import time; time.sleep(2)\"", timeout_seconds=0.3)
        self.assertFalse(res.success)
        self.assertIn("timed out", res.error)


class TestToolEngine(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name).resolve()
        self.engine = ToolEngine(workspace_roots=[self.root])

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_engine_tool_lifecycle(self):
        file_path = str(self.root / "test.txt")
        
        # 1. Write file
        w_res = self.engine.execute("write_file", {"path": file_path, "content": "alpha beta gamma"})
        self.assertTrue(w_res.success)

        # 2. Edit file
        e_res = self.engine.execute("edit_file", {"path": file_path, "target": "beta", "replacement": "delta"})
        self.assertTrue(e_res.success)

        # 3. Read file
        r_res = self.engine.execute("read_file", {"path": file_path})
        self.assertTrue(r_res.success)
        self.assertEqual(r_res.output, "alpha delta gamma")

        # 4. Unknown tool
        bad_res = self.engine.execute("non_existent_tool", {})
        self.assertFalse(bad_res.success)
        self.assertIn("Unrecognized tool", bad_res.error)

        # 5. Metrics tracking
        metrics = self.engine.metrics.to_dict()
        self.assertEqual(metrics["total_calls"], 4)
        self.assertEqual(metrics["successful_calls"], 3)
        self.assertEqual(metrics["failed_calls"], 1)


if __name__ == "__main__":
    unittest.main()
