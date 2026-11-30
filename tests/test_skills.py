"""Unit tests for Skill and SkillManager in frontierharness."""

import os
import tempfile
import unittest
from pathlib import Path

from frontierharness.skills import Skill, SkillManager
from frontierharness.engine import ToolEngine


class TestSkills(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.base_dir = Path(self.temp_dir.name)

        # Create mock skill 1
        self.skill1_dir = self.base_dir / "test-skill-one"
        self.skill1_dir.mkdir(parents=True)
        (self.skill1_dir / "SKILL.md").write_text(
            "---\n"
            "name: test-skill-one\n"
            "description: First test skill description\n"
            "---\n\n"
            "# Operational Rules\n"
            "Do surgical diffing.",
            encoding="utf-8",
        )
        scripts_dir = self.skill1_dir / "scripts"
        scripts_dir.mkdir()
        (scripts_dir / "helper.py").write_text("print('helper')", encoding="utf-8")

        # Create mock skill 2 (no scripts)
        self.skill2_dir = self.base_dir / "test-skill-two"
        self.skill2_dir.mkdir(parents=True)
        (self.skill2_dir / "SKILL.md").write_text(
            "---\n"
            "name: test-skill-two\n"
            "description: Second test skill without scripts\n"
            "---\n\n"
            "# Content",
            encoding="utf-8",
        )

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_discovery_and_frontmatter(self):
        mgr = SkillManager(custom_storage_path=self.base_dir)
        skills = mgr.discover()
        self.assertIn("test-skill-one", skills)
        self.assertIn("test-skill-two", skills)

        s1 = mgr.get_skill("test-skill-one")
        self.assertIsNotNone(s1)
        self.assertEqual(s1.name, "test-skill-one")
        self.assertEqual(s1.description, "First test skill description")
        self.assertIn("helper.py", s1.scripts)

        s2 = mgr.get_skill("test-skill-two")
        self.assertIsNotNone(s2)
        self.assertEqual(len(s2.scripts), 0)

    def test_custom_storage_path_configuration(self):
        mgr = SkillManager(custom_storage_path=self.base_dir)
        self.assertEqual(mgr.custom_storage_path, self.base_dir.resolve())

        # Test dynamic reconfiguration
        new_path = self.base_dir / "custom_location"
        new_path.mkdir()
        mgr.set_skills_directory(new_path)
        self.assertEqual(mgr.custom_storage_path, new_path.resolve())

    def test_env_var_configuration(self):
        env_path = self.base_dir / "env_skills"
        env_path.mkdir()
        old_env = os.environ.get("FRONTIER_SKILLS_PATH")
        try:
            os.environ["FRONTIER_SKILLS_PATH"] = str(env_path)
            mgr = SkillManager()
            self.assertEqual(mgr.custom_storage_path, env_path.resolve())
        finally:
            if old_env is not None:
                os.environ["FRONTIER_SKILLS_PATH"] = old_env
            else:
                os.environ.pop("FRONTIER_SKILLS_PATH", None)

    def test_install_skill(self):
        # Create external skill outside
        external_dir = self.base_dir / "external"
        external_dir.mkdir()
        skill_src = external_dir / "brand-new-skill"
        skill_src.mkdir()
        (skill_src / "SKILL.md").write_text(
            "---\n"
            "name: brand-new-skill\n"
            "description: Brand new skill installed dynamically\n"
            "---\n",
            encoding="utf-8",
        )

        target_dir = self.base_dir / "storage"
        target_dir.mkdir()

        mgr = SkillManager(custom_storage_path=target_dir)
        installed = mgr.install_skill(skill_src)
        self.assertEqual(installed.name, "brand-new-skill")
        self.assertTrue((target_dir / "brand-new-skill" / "SKILL.md").exists())
        self.assertIn("brand-new-skill", mgr.discover())

    def test_engine_tool_registration(self):
        mgr = SkillManager(custom_storage_path=self.base_dir)
        engine = ToolEngine(workspace_roots=[self.base_dir], skill_manager=mgr)

        tool_id = "skill_test_skill_one_helper"
        self.assertIn(tool_id, engine.list_tools())

    def test_system_prompt_addon(self):
        mgr = SkillManager(custom_storage_path=self.base_dir)
        addon = mgr.get_system_prompt_addon()
        self.assertIn("test-skill-one", addon)
        self.assertIn("First test skill description", addon)
        self.assertIn("helper.py", addon)


if __name__ == "__main__":
    unittest.main()
