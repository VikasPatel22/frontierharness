import unittest
import tempfile
from pathlib import Path

from frontierharness.checkpoint import CheckpointManager
from frontierharness.engine import ToolEngine
from frontierharness.session import SessionManager
from frontierharness.orchestrator import AdaptiveOrchestrator


class TestCheckpointManager(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name).resolve()
        self.mgr = CheckpointManager(storage_dir=self.root / "checkpoints", session_id="test_sess")

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_file_modification_undo(self):
        sample_file = self.root / "config.py"
        sample_file.write_text("API_PORT = 8000\n", encoding="utf-8")

        # Create checkpoint and record pre-mutation
        cp = self.mgr.create_checkpoint("step_1_port_change")
        self.mgr.record_pre_mutation(sample_file)

        # Mutate file
        sample_file.write_text("API_PORT = 9999\n", encoding="utf-8")
        self.assertEqual(sample_file.read_text(encoding="utf-8"), "API_PORT = 9999\n")

        # Revert
        res = self.mgr.revert()
        self.assertTrue(res["success"])
        self.assertIn(str(sample_file), res["reverted_files"])
        self.assertEqual(sample_file.read_text(encoding="utf-8"), "API_PORT = 8000\n")

    def test_new_file_creation_undo(self):
        new_file = self.root / "scratch.py"
        self.assertFalse(new_file.exists())

        # Checkpoint and record pre-mutation on non-existent file
        self.mgr.create_checkpoint("step_2_new_file")
        self.mgr.record_pre_mutation(new_file)

        # File gets created
        new_file.write_text("print('hello temp')", encoding="utf-8")
        self.assertTrue(new_file.exists())

        # Revert should delete the newly created file
        res = self.mgr.revert()
        self.assertTrue(res["success"])
        self.assertIn(str(new_file), res["deleted_files"])
        self.assertFalse(new_file.exists())


class TestOrchestratorCheckpointIntegration(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name).resolve()
        self.engine = ToolEngine(workspace_roots=[self.root])
        self.session = SessionManager(storage_dir=self.root / "sessions")
        self.orchestrator = AdaptiveOrchestrator(engine=self.engine, session=self.session)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_orchestrator_undo_restores_file_and_memory(self):
        target_file = self.root / "main.py"
        target_file.write_text("def run():\n    return 1\n", encoding="utf-8")

        # Step 1: Read file
        self.orchestrator.execute_as_role("explorer", "read_file", {"path": str(target_file)})
        events_before_edit = len(self.orchestrator.session.events)

        # Step 2: Implementer edits file
        self.orchestrator.execute_as_role("implementer", "edit_file", {
            "path": str(target_file),
            "target": "return 1",
            "replacement": "return 2",
        })
        self.assertIn("return 2", target_file.read_text(encoding="utf-8"))
        self.assertGreater(len(self.orchestrator.session.events), events_before_edit)

        # Trigger Undo
        undo_res = self.orchestrator.undo()
        self.assertTrue(undo_res["success"])

        # File is rewound on disk
        self.assertIn("return 1", target_file.read_text(encoding="utf-8"))

        # Verify undo event recorded
        undo_events = [e for e in self.orchestrator.session.events if e.event_type == "session_undo"]
        self.assertEqual(len(undo_events), 1)


if __name__ == "__main__":
    unittest.main()
