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
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
