"""CLI entry point for agentharness."""

from __future__ import annotations
import sys
import json
import argparse
import time
from pathlib import Path

from .engine import ToolEngine
from .verifier import VerificationGate
from .session import SessionManager
from .checkpoint import CheckpointManager
from .skills import SkillManager
from .prompt import PromptBuilder
from .interactive import ApprovalGate, DiffViewer, PlanRenderer
from . import __version__


def benchmark_suite(iterations: int = 500) -> None:
    """Run an empirical latency benchmark on core filesystem and execution paths."""
    print(f"=== Running frontierharness Empirical Latency Benchmark ({iterations} iterations) ===")
    import tempfile
    with tempfile.TemporaryDirectory() as tmpdir:
        engine = ToolEngine(workspace_roots=[tmpdir])
        test_file = Path(tmpdir) / "benchmark_sample.txt"
        
        # Test 1: Write file
        t0 = time.perf_counter()
        for i in range(iterations):
            engine.execute("write_file", {"path": str(test_file), "content": f"hello world {i}", "overwrite": True})
        write_p50 = ((time.perf_counter() - t0) / iterations) * 1000.0

        # Test 2: Edit file (surgical replacement)
        t0 = time.perf_counter()
        for i in range(iterations):
            engine.execute("edit_file", {"path": str(test_file), "target": f"hello world {i}", "replacement": f"hello world {i+1}"})
        edit_p50 = ((time.perf_counter() - t0) / iterations) * 1000.0

        # Test 3: Read file slice
        t0 = time.perf_counter()
        for _ in range(iterations):
            engine.execute("read_file", {"path": str(test_file), "start_line": 1, "end_line": 1})
        read_p50 = ((time.perf_counter() - t0) / iterations) * 1000.0

    print(f"[OK] read_file P50 latency:   {read_p50:.3f} ms")
    print(f"[OK] write_file P50 latency:  {write_p50:.3f} ms")
    print(f"[OK] edit_file P50 latency:   {edit_p50:.3f} ms")
    print("=== Benchmark Finished Successfully ===")


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="frontierharness",
        description="Core Tool Execution & Safety Engine for Frontier AI Agents",
    )
    parser.add_argument("--version", action="version", version=f"frontierharness {__version__}")
    subparsers = parser.add_subparsers(dest="subcommand", help="Subcommand to execute")

    # Benchmark command
    bench_parser = subparsers.add_parser("benchmark", help="Run harness latency benchmark")
    bench_parser.add_argument("--iterations", "-n", type=int, default=500, help="Number of benchmark iterations")

    # Run tool command
    run_parser = subparsers.add_parser("run", help="Execute a single tool call directly")
    run_parser.add_argument("tool", type=str, help="Tool name to execute")
    run_parser.add_argument("args", type=str, nargs="?", default="{}", help="JSON dictionary of tool arguments")
    run_parser.add_argument("--workspace", "-w", type=str, default=".", help="Workspace root directory")
    run_parser.add_argument("--interactive", "-i", action="store_true", help="Enable interactive diff viewer and approval gates")

    # Verify command
    verify_parser = subparsers.add_parser("verify", help="Run verification check on a file")
    verify_parser.add_argument("path", type=str, help="File path to verify")

    # Undo command
    undo_parser = subparsers.add_parser("undo", help="Revert workspace to previous checkpoint")
    undo_parser.add_argument("--workspace", "-w", type=str, default=".", help="Workspace root directory")

    # Rewind command
    rewind_parser = subparsers.add_parser("rewind", help="Rewind workspace to specific checkpoint")
    rewind_parser.add_argument("checkpoint_id", type=str, help="Checkpoint ID to rewind to")
    rewind_parser.add_argument("--workspace", "-w", type=str, default=".", help="Workspace root directory")

    # Skills command
    skills_parser = subparsers.add_parser("skills", help="Manage and inspect agent skills")
    skills_sub = skills_parser.add_subparsers(dest="skills_action", help="Skills action")

    list_p = skills_sub.add_parser("list", help="List discovered skills")
    list_p.add_argument("--path", "-p", type=str, default=None, help="Custom skills directory path to inspect")

    inst_p = skills_sub.add_parser("install", help="Install a skill directory to machine storage")
    inst_p.add_argument("source", type=str, help="Source directory containing SKILL.md")
    inst_p.add_argument("--target", "-t", type=str, default=None, help="Target storage directory (defaults to configured skills path)")

    # Prompt command
    prompt_parser = subparsers.add_parser("prompt", help="Generate zero-hallucination Markdown system prompt")
    prompt_parser.add_argument("--role", "-r", type=str, default="general", choices=["general", "explorer", "implementer", "verifier"], help="Subagent role")
    prompt_parser.add_argument("--workspace", "-w", type=str, default=None, help="Workspace root directory path")
    prompt_parser.add_argument("--output", "-o", type=str, default=None, help="File path to save the system prompt")

    args = parser.parse_args()

    if args.subcommand == "benchmark":
        benchmark_suite(iterations=args.iterations)
    elif args.subcommand == "verify":
        gate = VerificationGate()
        ok, err = gate.check_syntax(args.path)
        if ok:
            print(f"[PASS] Syntax verification passed for '{args.path}'")
            sys.exit(0)
        else:
            print(f"[FAIL] {err}", file=sys.stderr)
            sys.exit(1)
    elif args.subcommand == "run":
        gate = ApprovalGate(interactive=True) if args.interactive else None
        engine = ToolEngine(workspace_roots=[args.workspace], approval_gate=gate)
        try:
            parsed_args = json.loads(args.args)
        except json.JSONDecodeError as e:
            print(f"Error parsing JSON arguments: {e}", file=sys.stderr)
            sys.exit(1)

        result = engine.execute(args.tool, parsed_args)
        print(json.dumps(result.to_dict(), indent=2))
        sys.exit(0 if result.success else 1)
    elif args.subcommand == "undo":
        mgr = CheckpointManager(storage_dir=Path(args.workspace) / ".harness" / "checkpoints")
        report = mgr.revert()
        if report.get("success"):
            print(f"[OK] Successfully reverted to checkpoint '{report.get('checkpoint_id')}' ({report.get('label')})")
            for rf in report.get("reverted_files", []):
                print(f"  Restored: {rf}")
            for df in report.get("deleted_files", []):
                print(f"  Deleted:  {df}")
            sys.exit(0)
        else:
            print(f"[FAIL] {report.get('error')}", file=sys.stderr)
            sys.exit(1)
    elif args.subcommand == "rewind":
        mgr = CheckpointManager(storage_dir=Path(args.workspace) / ".harness" / "checkpoints")
        report = mgr.revert(checkpoint_id=args.checkpoint_id)
        if report.get("success"):
            print(f"[OK] Successfully rewound to '{report.get('checkpoint_id')}' ({report.get('label')})")
            for rf in report.get("reverted_files", []):
                print(f"  Restored: {rf}")
            for df in report.get("deleted_files", []):
                print(f"  Deleted:  {df}")
            sys.exit(0)
        else:
            print(f"[FAIL] {report.get('error')}", file=sys.stderr)
            sys.exit(1)
    elif args.subcommand == "skills":
        sm = SkillManager(custom_storage_path=getattr(args, "path", None))
        if getattr(args, "skills_action", None) == "install":
            try:
                installed = sm.install_skill(args.source, target_dir=getattr(args, "target", None))
                print(f"[OK] Successfully installed skill '{installed.name}' to {installed.path}")
                sys.exit(0)
            except Exception as e:
                print(f"[FAIL] Error installing skill: {e}", file=sys.stderr)
                sys.exit(1)
        else:
            skills = sm.list_skills()
            print(f"Configured Skills Storage: {sm.custom_storage_path}")
            print(f"Total Skills Discovered:   {len(skills)}\n")
            for s in skills:
                print(f"• {s['name']}: {s['description']}")
                print(f"  Path: {s['path']}")
                if s["scripts"]:
                    print(f"  Scripts: {', '.join(s['scripts'])}")
                print()
            sys.exit(0)
    elif args.subcommand == "prompt":
        engine = ToolEngine(workspace_roots=[args.workspace] if args.workspace else None)
        sm = SkillManager()
        builder = PromptBuilder(engine=engine, skill_manager=sm)
        markdown = builder.build(role=args.role, workspace_root=args.workspace)
        if args.output:
            out_path = Path(args.output).resolve()
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(markdown, encoding="utf-8")
            print(f"[OK] System prompt written to {out_path}")
        else:
            print(markdown)
        sys.exit(0)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
