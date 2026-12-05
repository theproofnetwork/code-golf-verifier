# Code golf verifier

This verifier accepts a Python 3.14.4 program if its source is strictly smaller than the challenge's byte limit and it passes every public test case.

## Create a challenge

Create a public GitHub repository with `tests.json` at its root. Set the challenge parameter `byte_limit` to an integer from 1 to 65,537. For example, a limit of 32 accepts programs of 31 bytes or fewer. Use the README of the challenge repository to describe the task and link to the public tests.

`tests.json` is a UTF-8 JSON array of 1–16 cases. Each case has a `stdin` and `stdout` string. Each string may encode to at most 8,192 UTF-8 bytes, including newlines.

```json
[
  {"stdin": "abc\n", "stdout": "cba\n"},
  {"stdin": "éñ\n", "stdout": "ñé\n"}
]
```

The platform validates and fixes the suite before the first market opens. The cases define correctness for the market. A program may use its knowledge of the public cases.

## Submit a program

Commit a regular file named `solution.py` at the root of a public GitHub repository and submit that commit. Every byte of the Git blob counts, including spaces, comments, line endings, and encoding markers. Other repository files are inaccessible to the program. For the sample challenge, one solution is `print(input()[::-1])`.

In the platform submission form, use **Submit a Python program**. API clients can select the same repository submission method with `"method": "repository"`.

Each case runs as a fresh Python process with the standard library, no network, its own stdin, and a two-second execution limit. Stdout must match the expected UTF-8 bytes exactly, including any final newline. The process must exit successfully. Stderr goes to the step log. The platform records the binary result when verification completes and can report an inconclusive run if infrastructure or quota prevents completion.

## Test and publish

CI builds both Linux AMD64 images and exercises the manifest with the platform's local sandbox tool using shallow Git bundles. The tests cover the strict limit, exact stdout, runtime failures, and challenge validation.

Run the **Code golf verifier** workflow manually on `main` to publish the images by commit SHA. On first publication, make the two GHCR packages public. The workflow summary contains the digest-pinned manifest. Register it with the platform API using the same Git commit, the slug `code-golf`, and `versions` set to `{"python":"3.14.4"}`. [Verifier author guide](https://github.com/theproofnetwork/platform/tree/main/verifiers)
