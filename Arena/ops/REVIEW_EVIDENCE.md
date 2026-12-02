# Reproduce an Arena submission locally

Use `review_evidence.py` from the Arena source checkout with Python 3.10 or later.
For a submission, publish a raw file URL pinned to a full commit and append
`#sha256=<64 hex digits>` to the evidence URL. Compute the SHA-256 over the
published file bytes using `shasum -a 256 FILE` (macOS) or `sha256sum FILE`
(Linux). Arena also accepts the digest in the submission summary.

From the submitted result, copy the public artifact URL, goal ID, revision and,
when available, worker ID. The worker ID is the submission identifier returned
by Arena. The public `api/workers` feed under the same Arena base address
includes `id`, `goal_id`, `revision` and `evidence_url` for each worker.
Save the raw file separately. If you leave out `--worker-id`, the receipt
identifies the goal, revision and bytes without identifying a particular attempt.

```sh
python3 Arena/ops/review_evidence.py candidate.lean \
  --goal-id "$goal_id" --revision "$revision" --worker-id "$worker_id" \
  --evidence-url "$artifact_url"
```

Use `--sha256` if the digest is in the summary. A matching digest confirms
byte-for-byte agreement with the published hash. The URL and Arena identifiers
are supplied by the reviewer. Preserve the public submission as the source for
them and take the expected digest from that submission.

## Run Lean locally

For a Lean submission, inspect the exact source first. Lean elaboration can
execute code. Run it only in a reviewer-controlled environment such as a
disposable offline VM with the installed toolchain and any required built
imports. Choose a directly installed `lean` binary from the approved toolchain.
The helper runs that binary on a private copy of the verified bytes, keeping
the trusted project as the working directory. Each `--lean-path` names a
directory with built imports, resolved relative to the project. The helper
uses those paths and the compiler's standard library without running Lake.
For a multi-file change or a file whose behavior depends on its source path,
use the task's pinned project build as the independent check.

This example uses the shipped Wilson-line fixture, whose digest below refers
to the checkout's file. It encodes the published character tables as inputs
and checks their finite invariant multiplicities.

```sh
python3 Arena/ops/review_evidence.py Arena/public/examples/wilson-line.lean \
  --goal-id preview-compactification --revision 3 \
  --sha256 3d2dde53cf4d5cff85d25f0f33a0281eb251fffdc6e9d580809164a9efdb7d52 \
  --lean /path/to/installed/bin/lean --lean-project . \
  --lean-log wilson-line-check.log > wilson-line-receipt.json
```

The JSON on stdout records the two digests, integrity result, and, when run,
the Lean version, exit status when available, and log digest. To keep compiler
output locally, supply `--lean-log` with a path that does not exist. Exit 0 means
the hash matched and any requested Lean check passed. Exit 1 means a mismatch
or unsuccessful Lean check. Exit 2 means invalid input or a local file error.

In Lean mode, `-E hasSorry` makes reported `sorry` diagnostics errors.
A successful invocation records compiler processing of the exact file. A
reviewer still checks the theorem's statement and axioms, imported results,
dependency revisions, and the physics against the approved brief and sources.
Use the Arena review reason to identify the artifact digest and explain what
the result establishes within the task's scope.
