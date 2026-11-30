import unittest
import tempfile
import json
from pathlib import Path

from frontierharness.engine import ToolEngine
from frontierharness.session import SessionManager, SessionEvent
from frontierharness.verifier import VerificationGate
from frontierharness.orchestrator import AdaptiveOrchestrator, ROLES


class TestSessionManager(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.storage_dir = Path(self.temp_dir.name)
        self.session = SessionManager(session_id="test_sess_01", storage_dir=self.storage_dir)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_append_and_persist_events(self):
        ev1 = self.session.append_event("user_prompt", {"prompt": "Build a parser"})
        ev2 = self.session.append_event("tool_call", {"name": "read_file", "args": {"path": "main.py"}})
        
        self.assertEqual(len(self.session.events), 2)
        self.assertTrue(self.session.storage_path.exists())

        # Verify disk persistence
        lines = self.session.storage_path.read_text(encoding="utf-8").strip().splitlines()
        self.assertEqual(len(lines), 2)
        loaded_first = json.loads(lines[0])
        self.assertEqual(loaded_first["event_type"], "user_prompt")

    def test_session_compaction(self):
        # Generate 12 events
        for i in range(12):
            self.session.append_event("tool_result", {
                "tool_name": "run_command",
                "success": True,
                "output": f"Massive command output data line {i} " * 20,
            })

        self.assertEqual(len(self.session.events), 12)
        compacted_count = self.session.compact(keep_recent_turns=2)
        self.assertGreater(compacted_count, 0)
        
        # Verify compaction checkpoint was recorded
        checkpoint_events = [e for e in self.session.events if e.event_type == "compaction_checkpoint"]
        self.assertEqual(len(checkpoint_events), 1)

    def test_load_existing_session(self):
        self.session.append_event("user_prompt", {"prompt": "Analyze dataset"})
        loaded = SessionManager.load(session_id="test_sess_01", storage_dir=self.storage_dir)
        self.assertEqual(len(loaded.events), 1)
        self.assertEqual(loaded.events[0].content["prompt"], "Analyze dataset")


class TestVerificationGate(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.gate = VerificationGate()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_check_syntax_python_valid_and_invalid(self):
        valid_py = self.root / "valid.py"
        valid_py.write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        ok, err = self.gate.check_syntax(str(valid_py))
        self.assertTrue(ok)
        self.assertIsNone(err)

        invalid_py = self.root / "invalid.py"
        invalid_py.write_text("def broken(:\n    pass\n", encoding="utf-8")
        ok, err = self.gate.check_syntax(str(invalid_py))
        self.assertFalse(ok)
        self.assertIn("SyntaxError", err)

    def test_check_syntax_json(self):
        valid_json = self.root / "config.json"
        valid_json.write_text('{"status": "ok", "retries": 3}', encoding="utf-8")
        ok, err = self.gate.check_syntax(str(valid_json))
        self.assertTrue(ok)

        invalid_json = self.root / "broken.json"
        invalid_json.write_text('{"bad": json,}', encoding="utf-8")
        ok, err = self.gate.check_syntax(str(invalid_json))
        self.assertFalse(ok)
        self.assertIn("JSONDecodeError", err)


class TestAdaptiveOrchestrator(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name).resolve()
        self.engine = ToolEngine(workspace_roots=[self.root])
        self.session = SessionManager(storage_dir=self.root / "sessions")
        self.orchestrator = AdaptiveOrchestrator(engine=self.engine, session=self.session)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_subagent_role_security_boundary(self):
        file_path = str(self.root / "app.py")
        
        # Explorer is NOT permitted to write_file
        res_blocked = self.orchestrator.execute_as_role(
            role="explorer",
            tool_name="write_file",
            args={"path": file_path, "content": "print('hello')", "overwrite": True},
        )
        self.assertFalse(res_blocked.success)
        self.assertIn("Security violation", res_blocked.error)

        # Implementer IS permitted to write_file
        res_allowed = self.orchestrator.execute_as_role(
            role="implementer",
            tool_name="write_file",
            args={"path": file_path, "content": "print('hello')", "overwrite": True},
        )
        self.assertTrue(res_allowed.success)

        # Explorer IS permitted to read_file
        res_read = self.orchestrator.execute_as_role(
            role="explorer",
            tool_name="read_file",
            args={"path": file_path},
        )
        self.assertTrue(res_read.success)
        self.assertEqual(res_read.output, "print('hello')")

    def test_plan_lifecycle_and_self_healing(self):
        steps = [
            {"title": "Explore codebase", "role": "explorer"},
            {"title": "Implement feature", "role": "implementer"},
        ]
        plan = self.orchestrator.set_plan(steps)
        self.assertEqual(len(plan), 2)

        # Introduce a broken file
        broken_file = str(self.root / "broken.py")
        self.orchestrator.execute_as_role(
            role="implementer",
            tool_name="write_file",
            args={"path": broken_file, "content": "def broken(:\n    pass\n", "overwrite": True},
        )

        # Run verification gate
        report = self.orchestrator.verify_and_heal()
        self.assertFalse(report.passed)
        self.assertFalse(report.syntax_ok)

        # Verify that a self-healing recovery step was automatically injected
        self.assertEqual(len(self.orchestrator.plan), 3)
        self.assertIn("Self-healing", self.orchestrator.plan[-1].title)


if __name__ == "__main__":
    unittest.main()
