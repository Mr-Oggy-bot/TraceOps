"""Fast checks for demo isolation, replay and synthetic coverage."""
from collections import Counter
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import community
import ci_test
from community import KEYS, configure
from scenario import inputs, key


class CommunityTests(unittest.TestCase):
    def test_ci_summary_counts_passes_once_and_rejects_incomplete_runs(self):
        from contextlib import redirect_stdout
        from io import StringIO
        with tempfile.TemporaryDirectory() as directory, patch.dict("os.environ", clear=True):
            log = Path(directory) / "private.log"
            results = "".join(f"Running {name}\n2 passed, 3 subtests passed in 1.2s\n"
                              for name in ci_test.SUITES[:-1])
            for tail, code in [("", 1), ("1 failed\n3 passed (2s)", 1), ("3 passed (2s)", 0)]:
                log.write_text(results + "sensitive example\nRunning seed\nunterminated outputRunning chromium\n" + tail)
                with redirect_stdout(StringIO()) as summary:
                    self.assertEqual(ci_test.summary(log, "", 2), code)
                self.assertNotIn("sensitive example", summary.getvalue())
                self.assertIn(f"Python passes | {2*(len(ci_test.SUITES)-1)}", summary.getvalue())

    def test_ci_command_and_all_suite_markers(self):
        from contextlib import redirect_stdout
        from io import StringIO
        import os
        calls = []
        with redirect_stdout(StringIO()) as output:
            community.verify(lambda *args: calls.append(args))
        stages = [line.removeprefix("Running ") for line in output.getvalue().splitlines()]
        self.assertEqual(stages, ["python", *community.CHECKS, "seed", "chromium"])
        self.assertEqual(sum("pytest" in cmd for cmd in calls), len(community.CHECKS)+1)
        self.assertIn("test:e2e", calls[-1])
        with tempfile.TemporaryDirectory() as directory, \
                patch.dict(os.environ, HOME=directory, PATH="bin", PRIVATE_TOKEN="dummy", clear=True), \
                patch("subprocess.check_output", side_effect=[b"", b"default\n"]), \
                patch.object(ci_test, "resources", return_value=(4096, 20480)), \
                patch.object(ci_test, "docker_idle", return_value=True), patch("subprocess.Popen") as start:
            start.return_value.poll.return_value = start.return_value.returncode = 0
            self.assertEqual(ci_test.run(Path(directory)/"private.log"), "")
            start.assert_called_once()
            self.assertEqual(start.call_args.args[0], ["python3", "scripts/community.py", "test"])
            self.assertNotIn("PRIVATE_TOKEN", start.call_args.kwargs["env"])

    def test_ci_refuses_low_memory_without_starting_docker(self):
        with patch.dict("os.environ", clear=True), patch("subprocess.check_output", return_value=b""), \
                patch.object(ci_test, "resources", return_value=(3071, 20480)), patch("subprocess.Popen") as child:
            self.assertIn("3072", ci_test.run(None))
            child.assert_not_called()

    def test_compose_uses_checkout_relative_paths_across_wsl(self):
        with tempfile.TemporaryDirectory(prefix="checkout with spaces ") as directory:
            root = Path(directory)
            configure(root / "tmp/demo.env")
            with (patch.object(community, "ROOT", root),
                  patch("sys.argv", ["community.py", "status"]),
                  patch("shutil.which", return_value="docker"),
                  patch("subprocess.run") as run):
                community.main()
            command = run.call_args.args[0]
            self.assertEqual(run.call_args.kwargs["cwd"], root)
            self.assertEqual(Path(command[command.index("--env-file") + 1]), Path("tmp/demo.env"))
            self.assertEqual(command[command.index("-f") + 1], "infrastructure/community.yml")

    def test_windows_shim_in_wsl_reports_the_missing_integration(self):
        with (patch.dict("os.environ", WSL_DISTRO_NAME="Ubuntu"),
              patch("sys.argv", ["community.py", "demo"]),
              patch("shutil.which", return_value="/mnt/c/DockerDesktop/resources/bin/docker"),
              patch("subprocess.run") as run):
            with self.assertRaisesRegex(SystemExit, "WSL integration"):
                community.main()
            run.assert_not_called()

    def test_compatibility_entry_points_share_compose_and_runtime(self):
        for name in ("demo.ps1", "dev.ps1"):
            wrapper = (community.ROOT / "scripts" / name).read_text()
            self.assertIn("'community.ps1') demo", wrapper)
            self.assertNotIn("docker-compose.yml", wrapper)
        compose = (community.ROOT / "infrastructure/community.yml").read_text()
        self.assertIn("RUNTIME: ${COMPOSE_PROJECT_NAME}-api:local", compose)
        self.assertIn("DB_READER_PASSWORD", compose.split("  worker:")[1].split("  redis:")[0])

    def test_credentials_are_distinct_and_reused(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "demo.env"
            values = configure(path)
            self.assertEqual(set(values), set(KEYS))
            self.assertEqual(len(set(values.values())), len(KEYS))
            self.assertEqual(values, configure(path))

    def test_replay_has_stable_distinct_keys_and_no_evaluator_fields(self):
        first, docs = inputs()
        self.assertEqual((first, docs), inputs())
        self.assertEqual(set(first), {"incidents", "jsonl", "deployments"})
        self.assertEqual(set(docs), {"documents"})
        ids = [item["id"] for item in first["incidents"]]
        self.assertEqual(len(ids), 2)
        self.assertEqual(len({key(name) for name in ["logs", "docs", *ids]}), 4)
        rows = [json.loads(line) for line in first["jsonl"].splitlines()]
        self.assertEqual({row["incident_id"] for row in rows}, {ids[0]})
        self.assertEqual(Counter((r["service"], r["severity"]) for r in rows),
                         {(s, k): 3 for s in ("checkout", "payment") for k in ("ERROR", "INFO")})
        self.assertTrue(all(row["ts"] < first["incidents"][1]["started_at"] for row in rows))
        self.assertNotIn("labels", json.dumps(first))


if __name__ == "__main__":
    unittest.main()
