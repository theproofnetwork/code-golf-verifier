#!/usr/bin/env python3
"""Generate the platform manifest from the published checker and runner images."""

import argparse
import json
import re

from rules import CASE_SECONDS, MAX_BYTE_LIMIT, MAX_CASES, MAX_IO_BYTES, MAX_TEST_FILE_BYTES

IMAGE = re.compile(r"[a-z0-9][a-z0-9._:/-]*@sha256:[0-9a-f]{64}")


def image(value):
    if len(value) > 300 or not IMAGE.fullmatch(value):
        raise argparse.ArgumentTypeError("expected a registry image pinned by sha256 digest")
    return value


def group(memory, disk):
    resources = {"cpus": 1, "memoryMb": memory, "diskMb": disk}
    return {"min": resources, "default": resources}


def output(name, maximum, **options):
    return {"name": name, "maxBytes": maximum, **options}


def check(name, group_name, checker, inputs, outputs=()):
    return {
        "name": name,
        "group": group_name,
        "image": checker,
        "command": ["/usr/local/bin/python3", "/opt/golf/check.py", name],
        "inputs": inputs,
        "outputs": list(outputs),
        "limits": {"pids": 32},
        "check": True,
    }


def manifest(checker, runner):
    return {
        "version": 1,
        "name": "code_golf",
        "parameters": {"challenge": {"source": "required", "fields": {"byte_limit": {
            "type": "integer",
            "label": "Exclusive byte limit",
            "description": "The Python source file must contain fewer bytes than this limit.",
            "min": 1,
            "max": MAX_BYTE_LIMIT,
            "example": 32,
        }}}},
        "submissionMethods": {
            "repository": {"source": "repository", "entrypoint": "verify", "fields": {}},
        },
        "presentation": {
            "challenge": {"rules": {
                "text": "The Python source must be strictly below the byte limit and match the expected stdout "
                        "for every public test case.",
                "docsPath": "README.md",
            }},
            "submissionMethods": {
                "repository": {
                    "label": "Submit a Python program",
                    "instructions": "Commit solution.py at the root of a public GitHub repository and submit that commit.",
                    "docsPath": "README.md",
                },
            },
        },
        "groups": {"snapshot": group(512, 512), "run": group(256, 64), "judge": group(128, 64)},
        "entrypoints": {
            "check_challenge": {
                "inputs": ["challenge"],
                "steps": [check("challenge", "snapshot", checker, ["job.challenge"],
                                [output("suite", MAX_TEST_FILE_BYTES)])],
                "evidence": ["challenge.suite"],
                "results": {"suite": "challenge.suite"},
            },
            "verify": {
                "inputs": ["suite", "submission"],
                "steps": [
                    check("prepare", "snapshot", checker, ["job.suite", "job.submission"], [
                        output("source", MAX_BYTE_LIMIT - 1), output("cases", 1_000_000, json=True),
                    ]),
                    {
                        "name": "run",
                        "group": "run",
                        "image": runner,
                        "command": ["/usr/local/bin/python3", "/opt/golf/run_case.py"],
                        "inputs": ["prepare.source"],
                        "outputs": [output("stdout", MAX_IO_BYTES)],
                        "limits": {"pids": 16, "seconds": CASE_SECONDS + 3},
                        "untrusted": True,
                        "rejectOnFailure": "program_failed",
                        "forEach": {"list": "prepare.cases", "max": MAX_CASES},
                    },
                    check("judge", "judge", checker, ["job.suite", "run.stdout"]),
                ],
            },
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checker", type=image)
    parser.add_argument("runner", type=image)
    args = parser.parse_args()
    print(json.dumps(manifest(args.checker, args.runner), indent=2))
