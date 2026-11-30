import unittest
from pathlib import Path

from frontierharness.process import DockerSandbox, SubprocessManager


class TestDockerSandbox(unittest.TestCase):
    def test_docker_command_builder(self):
        sandbox = DockerSandbox(
            image="alpine:latest",
            workspace_dir="/mock/workspace",
            network_disabled=True,
            memory_limit="256m",
            cpu_quota=0.5,
        )

        cmd = sandbox.build_docker_command("ls -la", env={"DEBUG": "1"})

        self.assertIn("docker", cmd)
        self.assertIn("run", cmd)
        self.assertIn("--rm", cmd)
        self.assertIn("--network", cmd)
        self.assertIn("none", cmd)
        self.assertIn("-m", cmd)
        self.assertIn("256m", cmd)
        self.assertIn("--cpus=0.5", cmd)
        self.assertIn("-e", cmd)
        self.assertIn("DEBUG=1", cmd)
        self.assertIn("alpine:latest", cmd)
        self.assertIn("/bin/sh", cmd)
        self.assertIn("ls -la", cmd)

    def test_subprocess_manager_docker_mode_fallback(self):
        # Create a sandbox pointing to non-existent docker daemon
        sandbox = DockerSandbox()
        # Mock availability as False
        sandbox.is_available = lambda: False

        manager = SubprocessManager(docker_sandbox=sandbox, use_docker=True)
        res = manager.run_command("echo test", use_docker=True)

        self.assertFalse(res.success)
        self.assertIn("Docker sandbox requested", res.error)
        self.assertEqual(res.metadata.get("sandbox"), "docker")


if __name__ == "__main__":
    unittest.main()
