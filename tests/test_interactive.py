import io
import unittest
import tempfile
from pathlib import Path

from frontierharness.interactive import DiffViewer, PlanRenderer, ApprovalGate
from frontierharness.engine import ToolEngine
from frontierharness.orchestrator import AdaptiveOrchestrator


class TestDiffViewer(unittest.TestCase):
    def test_compute_diff_stats(self):
        old = "line 1\nline 2\nline 3\n"
        new = "line 1\nline two modified\nline 3\nline 4 added\n"
        diff_info = DiffViewer.compute_diff(old, new, file_path="demo.txt")

        self.assertEqual(diff_info["file_path"], "demo.txt")
        self.assertEqual(diff_info["additions"], 2)  # 2 lines added
        self.assertEqual(diff_info["deletions"], 1)  # 1 line removed
        self.assertTrue(len(diff_info["diff_lines"]) > 0)

    def test_render_diff(self):
        diff_info = {
            "file_path": "sample.py",
            "additions": 1,
            "deletions": 1,
            "diff_lines": [
                "@@ -1,2 +1,2 @@",
                "-old_value = 10",
                "+new_value = 20",
            ],
        }
        out = io.StringIO()
        DiffViewer.render_diff(diff_info, reason="refactor", out_stream=out)
        output = out.getvalue()

        from frontierharness.context import strip_ansi
        plain = strip_ansi(output)
        self.assertIn("Pending edit", plain)
        self.assertIn("sample.py", plain)
        self.assertIn("+1 -1", plain)
        self.assertIn("Reason: refactor", plain)


class TestPlanRenderer(unittest.TestCase):
    def test_render_checklist(self):
        steps = [
            {"title": "Explore files", "status": "done"},
            {"title": "Implement patch", "status": "in_progress"},
            {"title": "Run test suite", "status": "pending"},
        ]
        out = io.StringIO()
        rendered = PlanRenderer.render(
            steps=steps,
            current_action="Implementing patch...",
            thought_summary="Locating exact lines",
            out_stream=out,
        )

        self.assertIn("1/3 steps · Implementing patch...", rendered)
        self.assertIn("✓", rendered)
        self.assertIn("●", rendered)
        self.assertIn("○", rendered)
        self.assertIn("Thought: Locating exact lines", rendered)


class TestApprovalGate(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name).resolve()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_approval_accepted(self):
        in_stream = io.StringIO("y\n")
        out_stream = io.StringIO()
        gate = ApprovalGate(interactive=True, in_stream=in_stream, out_stream=out_stream)

        approved = gate.request_file_edit("demo.py", "a = 1", "a = 2")
        self.assertTrue(approved)
        self.assertIn("Accept this file edit?", out_stream.getvalue())

    def test_approval_rejected(self):
        in_stream = io.StringIO("n\n")
        out_stream = io.StringIO()
        gate = ApprovalGate(interactive=True, in_stream=in_stream, out_stream=out_stream)

        approved = gate.request_file_edit("demo.py", "a = 1", "a = 2")
        self.assertFalse(approved)

    def test_always_allow_flag(self):
        in_stream = io.StringIO("a\n")
        out_stream = io.StringIO()
        gate = ApprovalGate(interactive=True, in_stream=in_stream, out_stream=out_stream)

        # First prompt: chooses 'a' (always allow)
        approved1 = gate.request_file_edit("demo.py", "a = 1", "a = 2")
        self.assertTrue(approved1)
        self.assertTrue(gate.always_accept)

        # Second prompt: should automatically approve without reading stdin
        approved2 = gate.request_file_edit("demo.py", "a = 2", "a = 3")
        self.assertTrue(approved2)

    def test_engine_integration_with_gate_rejection(self):
        file_path = self.root / "app.py"
        file_path.write_text("status = 'pending'\n", encoding="utf-8")

        in_stream = io.StringIO("n\n")
        out_stream = io.StringIO()
        gate = ApprovalGate(interactive=True, in_stream=in_stream, out_stream=out_stream)
        engine = ToolEngine(workspace_roots=[self.root], approval_gate=gate)

        res = engine.execute("edit_file", {
            "path": str(file_path),
            "target": "status = 'pending'",
            "replacement": "status = 'active'",
        })

        self.assertFalse(res.success)
        self.assertIn("rejected by user", res.error)
        # Content on disk must NOT have changed
        self.assertEqual(file_path.read_text(encoding="utf-8"), "status = 'pending'\n")

    def test_engine_integration_with_gate_acceptance(self):
        file_path = self.root / "app.py"
        file_path.write_text("status = 'pending'\n", encoding="utf-8")

        in_stream = io.StringIO("y\n")
        out_stream = io.StringIO()
        gate = ApprovalGate(interactive=True, in_stream=in_stream, out_stream=out_stream)
        engine = ToolEngine(workspace_roots=[self.root], approval_gate=gate)

        res = engine.execute("edit_file", {
            "path": str(file_path),
            "target": "status = 'pending'",
            "replacement": "status = 'active'",
        })

        self.assertTrue(res.success)
        self.assertEqual(file_path.read_text(encoding="utf-8"), "status = 'active'\n")


if __name__ == "__main__":
    unittest.main()
