"""Read platform snapshots and judge output without executing submitted code."""

import base64
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from rules import MAX_BYTE_LIMIT, MAX_CASES, MAX_IO_BYTES, MAX_TEST_FILE_BYTES

IN = Path("/in")
OUT = Path("/out")
SNAPSHOT = "refs/heads/snapshot"


class InvalidFile(Exception):
    """The snapshot contains no usable file at the required path."""


def git(*args):
    return subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", *args],
        env={"PATH": "/usr/bin:/bin", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null"},
        check=True,
        stdout=subprocess.PIPE,
    ).stdout


def snapshot_file(side, commit, name, maximum):
    """Return the regular Git blob as committed, with no checkout or filters."""
    if not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", commit):
        raise ValueError("Invalid snapshot commit")
    with tempfile.TemporaryDirectory() as repo:
        object_format = "sha256" if len(commit) == 64 else "sha1"
        git("init", "--quiet", "--bare", f"--object-format={object_format}", repo)
        # Platform snapshots retain the commit ID and omit its parents.
        (Path(repo) / "shallow").write_text(commit + "\n", encoding="ascii")
        git("-C", repo, "fetch", "--quiet", "--no-tags", "--no-write-fetch-head",
            str(IN / f"job.{side}"), f"{SNAPSHOT}:{SNAPSHOT}")
        if git("-C", repo, "rev-parse", SNAPSHOT).strip().decode("ascii") != commit:
            raise ValueError("Snapshot commit disagrees with job metadata")
        entry = git("-C", repo, "ls-tree", commit, "--", name).split()
        if not entry or entry[0] not in {b"100644", b"100755"}:
            raise InvalidFile(f"Include a regular file named {name} at the repository root.")
        blob = entry[2].decode("ascii")
        if int(git("-C", repo, "cat-file", "-s", blob)) > maximum:
            raise InvalidFile(f"{name} must be at most {maximum} bytes.")
        return git("-C", repo, "cat-file", "blob", blob)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(name, value):
    (OUT / name).write_text(json.dumps(value, separators=(",", ":")), encoding="ascii")


def verdict(status, reason="ok", message=""):
    write_json("verdict.json", {"status": status, "reason": reason, "message": message})


def unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise InvalidFile("tests.json contains a duplicate field.")
    return fields


def test_cases(raw):
    try:
        cases = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_fields)
        if not isinstance(cases, list) or not 1 <= len(cases) <= MAX_CASES:
            raise InvalidFile(f"tests.json must list 1 to {MAX_CASES} cases.")
        for index, case in enumerate(cases, 1):
            if not isinstance(case, dict) or case.keys() != {"stdin", "stdout"}:
                raise InvalidFile(f"Case {index} must have stdin and stdout fields.")
            for field, text in case.items():
                if not isinstance(text, str) or len(text.encode("utf-8")) > MAX_IO_BYTES:
                    raise InvalidFile(f"Case {index} {field} must be a UTF-8 string of at most {MAX_IO_BYTES} bytes.")
        return cases
    except (ValueError, RecursionError) as error:
        raise InvalidFile("tests.json must contain valid UTF-8 JSON strings.") from error


def check_challenge():
    challenge = read_json(IN / "job.json")["challenge"]
    try:
        cases = test_cases(snapshot_file("challenge", challenge["commit"], "tests.json", MAX_TEST_FILE_BYTES))
    except InvalidFile as error:
        verdict("reject", "invalid_tests", str(error))
        return
    write_json("suite", cases)
    verdict("accept")


def prepare():
    job = read_json(IN / "job.json")
    limit = job["challenge"]["params"]["byte_limit"]
    if type(limit) is not int or not 1 <= limit <= MAX_BYTE_LIMIT:
        raise ValueError("Invalid byte_limit")
    try:
        source = snapshot_file("submission", job["submission"]["commit"], "solution.py", limit - 1)
    except InvalidFile as error:
        verdict("reject", "invalid_source", str(error))
        return
    cases = read_json(IN / "job.suite")
    (OUT / "source").write_bytes(source)
    # Fan-out values pass through the platform's JSON store. Encode stdin so
    # it can contain every UTF-8 byte, including NUL.
    inputs = [base64.b64encode(case["stdin"].encode("utf-8")).decode("ascii") for case in cases]
    write_json("cases", [{"value": data} for data in inputs])
    verdict("accept")


def judge():
    for index, case in enumerate(read_json(IN / "job.suite")):
        actual = (IN / f"run-{index}.stdout").read_bytes()
        if actual != case["stdout"].encode("utf-8"):
            verdict("reject", "wrong_output", f"Case {index + 1} produced different stdout.")
            return
    verdict("accept")


if __name__ == "__main__":
    {"challenge": check_challenge, "prepare": prepare, "judge": judge}[sys.argv[1]]()
