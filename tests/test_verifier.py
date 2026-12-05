"""Exercise the complete manifest using the platform's local sandbox runner."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, os.environ["PLATFORM_VERIFIER_TOOLS"])
from local import Run
from make_manifest import manifest
from rules import MAX_CASES, MAX_IO_BYTES

CHECK = "local/checker@sha256:" + "a" * 64
RUN = "local/runner@sha256:" + "b" * 64


def git(*args):
    return subprocess.check_output(["git", *args]).decode().strip()


class VerifierTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.images = {CHECK: os.environ["CHECKER_ROOTFS"], RUN: os.environ["RUNNER_ROOTFS"]}

    def snapshot(self, side, name, content):
        repository = self.root / side
        bundle = self.root / f"{side}.bundle"
        shallow = self.root / f"{side}.git"
        git("init", "-q", "-b", "main", str(repository))
        commit = ["-C", str(repository), "-c", "user.name=Test", "-c", "user.email=test@example.test", "commit", "-qm"]
        git(*commit, "parent", "--allow-empty")
        if content is not None:
            path = repository / name
            if isinstance(content, str):
                path.symlink_to(content)
            else:
                path.write_bytes(content)
            git("-C", str(repository), "add", name)
        git(*commit, "snapshot", "--allow-empty")
        git("init", "-q", "--bare", str(shallow))
        git("-C", str(shallow), "fetch", "-q", "--depth=1", repository.as_uri(), "main:refs/heads/snapshot")
        git("-C", str(shallow), "bundle", "create", str(bundle), "refs/heads/snapshot")
        return git("-C", str(shallow), "rev-parse", "refs/heads/snapshot"), bundle

    def run_entry(self, entry, inputs, params):
        run = Run(manifest(CHECK, RUN), entry, self.images, self.root / entry,
                  self.root / "cache", inputs, params, None)
        result = run.go()
        return result, run

    def challenge(self, tests, limit):
        content = json.dumps(tests).encode() if isinstance(tests, list) else tests
        commit, bundle = self.snapshot("challenge", "tests.json", content)
        params = {"challenge": {"commit": commit, "params": {"byte_limit": limit}}}
        return self.run_entry("check_challenge", {"challenge": bundle}, params), params

    def verify(self, source, limit, tests=None):
        if tests is None:
            tests = [{"stdin": "abc\n", "stdout": "abc\n"}, {"stdin": "é\n", "stdout": "é\n"}]
        (result, challenge), params = self.challenge(tests, limit)
        self.assertEqual(result, ("passed", "ok"), challenge.logs)
        commit, bundle = self.snapshot("submission", "solution.py", source)
        params["submission"] = {"commit": commit, "params": {}}
        return self.run_entry("verify", {"suite": challenge.files["challenge.suite"], "submission": bundle}, params)

    def test_passes_below_limit(self):
        source = b"print(input())\n"
        result, run = self.verify(source, len(source) + 1)
        self.assertEqual(result, ("passed", "ok"), run.logs)
        self.assertEqual(run.ran, ["prepare", "run-0", "run-1", "judge"])

    def test_exact_limit_counts_committed_bytes(self):
        source = "print(input()) # é\r\n"
        result, run = self.verify(source.encode(), len(source.encode()))
        self.assertEqual(result, ("rejected", "invalid_source"), run.logs)
        self.assertEqual(run.ran, ["prepare"])

    def test_mismatch_in_second_case(self):
        result, run = self.verify(b"print('abc')", 40)
        self.assertEqual(result, ("rejected", "wrong_output"), run.logs)
        self.assertIn("Case 2", run.logs["judge"])

    def test_whitespace_is_part_of_stdout(self):
        result, run = self.verify(b"print(input(),end='')", 40)
        self.assertEqual(result, ("rejected", "wrong_output"), run.logs)

    def test_empty_files_and_streams(self):
        result, run = self.verify(b"", 1, [{"stdin": "", "stdout": ""}])
        self.assertEqual(result, ("passed", "ok"), run.logs)

    def test_runner_receives_only_one_input(self):
        source = b"import os;print(sorted(os.listdir('/in')))"
        stdout = "['item.json', 'job.json', 'prepare.source']\n"
        result, run = self.verify(source, 100, [{"stdin": "", "stdout": stdout}])
        self.assertEqual(result, ("passed", "ok"), run.logs)

    def test_nonzero_exit_rejects_even_with_matching_output(self):
        result, run = self.verify(b"print(input());raise SystemExit(200)", 60)
        self.assertEqual(result, ("rejected", "program_failed"), run.logs)

    def test_timeout(self):
        result, run = self.verify(b"while True: pass", 20)
        self.assertEqual(result, ("rejected", "program_failed"), run.logs)
        self.assertIn("time limit", run.logs["run-0"])

    def test_excess_output(self):
        source = f"print('x'*{MAX_IO_BYTES+1},end='')".encode()
        result, run = self.verify(source, 100, [{"stdin": "", "stdout": "x" * MAX_IO_BYTES}])
        self.assertEqual(result, ("rejected", "program_failed"), run.logs)

    def test_missing_source(self):
        result, run = self.verify(None, 30)
        self.assertEqual(result, ("rejected", "invalid_source"), run.logs)

    def test_symlink_source(self):
        result, run = self.verify("README.md", 30)
        self.assertEqual(result, ("rejected", "invalid_source"), run.logs)

    def test_empty_suite(self):
        ((result, run), _) = self.challenge([], 30)
        self.assertEqual(result, ("rejected", "invalid_tests"), run.logs)

    def test_invalid_unicode(self):
        ((result, run), _) = self.challenge([{"stdin": "\ud800", "stdout": ""}], 30)
        self.assertEqual(result, ("rejected", "invalid_tests"), run.logs)

    def test_duplicate_fields(self):
        ((result, run), _) = self.challenge(b'[{"stdin":"", "stdin":"", "stdout":""}]', 30)
        self.assertEqual(result, ("rejected", "invalid_tests"), run.logs)

    def test_suite_at_size_limits(self):
        stream = "\0" * MAX_IO_BYTES
        source = b"import sys;sys.stdout.buffer.write(sys.stdin.buffer.read())"
        result, run = self.verify(source, 100, [{"stdin": stream, "stdout": stream}] * MAX_CASES)
        self.assertEqual(result, ("passed", "ok"), run.logs)


if __name__ == "__main__":
    unittest.main()
