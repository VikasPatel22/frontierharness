"""Unit tests for PromptBuilder in frontierharness."""

import tempfile
import unittest
from pathlib import Path

from frontierharness.engine import ToolEngine
from frontierharness.skills import SkillManager
from frontierharness.prompt import PromptBuilder, ROLE_DIRECTIVES


class TestPromptBuilder(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temp_dir.name)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_default_general_prompt(self):
        builder = PromptBuilder()
        prompt = builder.build()

        self.assertIn("# System Prompt: Frontier AI Agent Operational Directives", prompt)
        self.assertIn("Surgical Diffing Law", prompt)
        self.assertIn("Path Traversal Law", prompt)
        self.assertIn("Verification Before Completion Law", prompt)
        self.assertIn("Time-Travel Rollback Law", prompt)
        self.assertIn("Bounded Process Supervision", prompt)
        self.assertIn("read_file", prompt)
        self.assertIn("edit_file", prompt)

    def test_role_specialization_explorer(self):
        builder = PromptBuilder()
        prompt = builder.build(role="explorer")

        self.assertIn("Explorer Subagent (Read-Only)", prompt)
        self.assertIn("STRICTLY READ-ONLY", prompt)
        self.assertIn("read_file", prompt)
        self.assertIn("list_dir", prompt)
        # Explorer shouldn't have edit_file in its allowed list
        self.assertNotIn("edit_file(path, target", prompt)

    def test_role_specialization_implementer(self):
        builder = PromptBuilder()
        prompt = builder.build(role="implementer")

        self.assertIn("Implementer Subagent", prompt)
        self.assertIn("edit_file", prompt)
        self.assertIn("write_file", prompt)

    def test_role_specialization_verifier(self):
        builder = PromptBuilder()
        prompt = builder.build(role="verifier")

        self.assertIn("Verifier Subagent", prompt)
        self.assertIn("adversarial quality gate", prompt)
        self.assertIn("run_command", prompt)

    def test_workspace_boundary_injection(self):
        builder = PromptBuilder()
        prompt = builder.build(workspace_root=str(self.workspace))

        self.assertIn(f"**Workspace Root**: `{self.workspace}`", prompt)

    def test_to_message_dict(self):
        builder = PromptBuilder()
        msg = builder.to_message(role="general")

        self.assertIsInstance(msg, dict)
        self.assertEqual(msg["role"], "system")
        self.assertIn("Surgical Diffing Law", msg["content"])

    def test_save_to_file(self):
        builder = PromptBuilder()
        out_file = self.workspace / "saved_prompt.md"
        saved = builder.save(out_file, role="implementer")

        self.assertTrue(saved.exists())
        content = saved.read_text(encoding="utf-8")
        self.assertIn("Implementer Subagent", content)

    def test_custom_tool_integration(self):
        engine = ToolEngine(workspace_roots=[self.workspace])
        engine.register_tool("custom_analyzer", lambda: None, description="Runs deep AST analysis.")
        builder = PromptBuilder(engine=engine)
        prompt = builder.build(role="general")

        self.assertIn("custom_analyzer", prompt)
        self.assertIn("Runs deep AST analysis.", prompt)


if __name__ == "__main__":
    unittest.main()
