"""Skill discovery, custom machine directory configuration, and script-tool binding."""

from __future__ import annotations
import os
import re
import shutil
from pathlib import Path
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any, Union

from .exceptions import HarnessError

_FRONTMATTER_PATTERN = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)


@dataclass
class Skill:
    """Represents a discovered agent skill directory."""
    name: str
    description: str
    path: Path
    skill_file: Path
    instructions: str
    scripts: Dict[str, Path] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "path": str(self.path),
            "scripts": [s for s in self.scripts.keys()],
        }


class SkillManager:
    """
    Discovers, manages, and executes modular agent skills from configurable local directories.
    
    Supports custom machine paths, YAML frontmatter parsing, dynamic script-tool registration,
    and system prompt synthesis for LLM agents.
    """

    def __init__(
        self,
        skills_dirs: Optional[List[Union[str, Path]]] = None,
        custom_storage_path: Optional[Union[str, Path]] = None,
    ):
        self.custom_storage_path = Path(
            custom_storage_path or os.environ.get("FRONTIER_SKILLS_PATH") or (Path.home() / ".gemini" / "config" / "skills")
        ).resolve()

        # Build list of search directories
        dirs_to_search: List[Path] = [self.custom_storage_path]
        if skills_dirs:
            dirs_to_search.extend([Path(d).resolve() for d in skills_dirs])

        # Add current workspace skills if present
        workspace_skills = Path.cwd() / ".agent" / "skills"
        if workspace_skills.exists():
            dirs_to_search.append(workspace_skills.resolve())

        self.skills_dirs = dirs_to_search
        self._skills: Dict[str, Skill] = {}
        self.discover()

    def set_skills_directory(self, path: Union[str, Path]) -> None:
        """Configure where skills are stored and discovered on the machine."""
        resolved = Path(path).resolve()
        resolved.mkdir(parents=True, exist_ok=True)
        self.custom_storage_path = resolved
        if resolved not in self.skills_dirs:
            self.skills_dirs.insert(0, resolved)
        self.discover()

    def discover(self) -> Dict[str, Skill]:
        """Scan configured skill directories for SKILL.md specifications."""
        self._skills.clear()

        for s_dir in self.skills_dirs:
            if not s_dir.exists() or not s_dir.is_dir():
                continue

            for item in s_dir.iterdir():
                if not item.is_dir():
                    continue

                skill_md = item / "SKILL.md"
                if not skill_md.exists():
                    continue

                skill = self._parse_skill_file(item, skill_md)
                if skill and skill.name not in self._skills:
                    self._skills[skill.name] = skill

        return dict(self._skills)

    def _parse_skill_file(self, folder: Path, skill_md: Path) -> Optional[Skill]:
        try:
            content = skill_md.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None

        name = folder.name
        description = "Agent operational skill specification."
        instructions = content

        match = _FRONTMATTER_PATTERN.match(content)
        if match:
            frontmatter_text = match.group(1)
            instructions = content[match.end():].strip()

            for line in frontmatter_text.splitlines():
                if line.startswith("name:"):
                    name = line.split("name:", 1)[1].strip().strip("\"'")
                elif line.startswith("description:"):
                    description = line.split("description:", 1)[1].strip().strip("\"'")

        # Discover executable scripts in scripts/ subdirectory
        scripts_map: Dict[str, Path] = {}
        scripts_dir = folder / "scripts"
        if scripts_dir.exists() and scripts_dir.is_dir():
            for script_file in scripts_dir.iterdir():
                if script_file.is_file() and script_file.suffix in (".py", ".sh", ".ps1", ".bat"):
                    scripts_map[script_file.name] = script_file

        return Skill(
            name=name,
            description=description,
            path=folder,
            skill_file=skill_md,
            instructions=instructions,
            scripts=scripts_map,
        )

    def get_skill(self, name: str) -> Optional[Skill]:
        """Retrieve a skill by name."""
        return self._skills.get(name)

    def list_skills(self) -> List[Dict[str, Any]]:
        """Return list of all discovered skills with metadata."""
        return [s.to_dict() for s in self._skills.values()]

    def install_skill(
        self,
        source_dir: Union[str, Path],
        target_dir: Optional[Union[str, Path]] = None,
    ) -> Skill:
        """Install a new skill directory into the machine's configured skills path."""
        src = Path(source_dir).resolve()
        if not src.exists() or not src.is_dir():
            raise HarnessError(f"Skill source directory not found: '{src}'")

        skill_md = src / "SKILL.md"
        if not skill_md.exists():
            raise HarnessError(f"Source directory '{src}' does not contain a SKILL.md file.")

        destination_base = Path(target_dir).resolve() if target_dir else self.custom_storage_path
        destination_base.mkdir(parents=True, exist_ok=True)

        dest = destination_base / src.name
        if dest.exists():
            shutil.rmtree(dest)

        shutil.copytree(src, dest)
        self.discover()

        installed = self.get_skill(src.name)
        if not installed:
            raise HarnessError(f"Failed to load installed skill '{src.name}'.")
        return installed

    def register_tools_to_engine(self, engine: Any) -> int:
        """
        Automatically bind all discovered skill scripts as callable tools on ToolEngine.
        Returns the number of registered script tools.
        """
        registered = 0
        for skill_name, skill in self._skills.items():
            for script_name, script_path in skill.scripts.items():
                tool_identifier = f"skill_{skill_name.replace('-', '_')}_{script_path.stem}"

                def make_handler(p=script_path):
                    def handler(**kwargs) -> Any:
                        args_list = [f"--{k}={v}" for k, v in kwargs.items()]
                        cmd = f"python \"{p}\" {' '.join(args_list)}"
                        return engine.proc.run_command(command=cmd)
                    return handler

                desc = f"Execute skill script '{script_name}' from '{skill_name}'."
                engine.register_tool(tool_identifier, make_handler(), description=desc)
                registered += 1

        return registered

    def get_system_prompt_addon(self) -> str:
        """Synthesize markdown guidelines summarizing available skills for LLMs."""
        if not self._skills:
            return ""

        lines = ["\n# Available Agent Skills\n"]
        for s in self._skills.values():
            lines.append(f"- **{s.name}**: {s.description}")
            if s.scripts:
                lines.append(f"  *Scripts*: {', '.join(s.scripts.keys())}")
        return "\n".join(lines)
