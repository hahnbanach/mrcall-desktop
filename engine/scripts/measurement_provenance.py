"""Reproduce the measured resource offline from the frozen source and protected data history."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import derive_thresholds as derive
import measurement_common as common
import measurement_runs as runs
import model_table_measured as daily
import model_table_records as records
import model_table_results as journal

SOURCE = "08858d1f4b83e822eca35094834ad88961715fc5"
BOOTSTRAP = "8087fbf29eedd6b9861e4e8dd237f377b7f7f910"
PROTECTED = "refs/remotes/origin/model-table"
MEASURED = "v1/measured.json"
RESULTS = "v1/results.json"
PLAN = "tests/fixtures/measurement/records/2026-10-11/plan.json"


class HistoryUnavailable(RuntimeError):
    """The source or protected Git history required to verify the resource is missing."""


def git(repo, *args):
    return subprocess.check_output(["git", "-C", repo, *args], stderr=subprocess.PIPE)


def revision(repo, ref):
    try:
        return git(repo, "rev-parse", "--verify", f"{ref}^{{commit}}").decode().strip()
    except subprocess.CalledProcessError as err:
        raise HistoryUnavailable(
            f"Missing Git history for {ref}. Fetch full main and model-table."
        ) from err


def verify_bootstrap(repo, frozen):
    revision(repo, SOURCE)
    if git(repo, "rev-parse", "--is-shallow-repository").strip() == b"true":
        raise HistoryUnavailable("The frozen measurement plan needs full source history.")
    with tempfile.TemporaryDirectory() as directory:
        clone = Path(directory) / "source"
        output = Path(directory) / "measured.json"
        git(repo, "clone", "--quiet", "--local", "--shared", "--no-checkout", ".", str(clone))
        git(clone, "checkout", "--quiet", "--detach", SOURCE)
        subprocess.run(
            [sys.executable, "scripts/derive_thresholds.py", "--plan", PLAN, "--out", str(output)],
            check=True,
            cwd=clone / "engine",
            stdout=subprocess.PIPE,
        )
        if output.read_bytes() != frozen:
            raise ValueError(
                f"{SOURCE} derivation differs from the protected bootstrap {BOOTSTRAP}"
            )


def replay(before, checkpoint, requirements):
    """Replay the journal against the existing role and reference, in paid-result order."""
    journal.check(checkpoint)
    keys = set()
    hashes = {role: daily.key(body) for role, body in before["roles"].items()}
    for entry in checkpoint["results"]:
        key = journal.key(entry)
        if key in keys:
            raise ValueError(f"Duplicate measurement in checkpoint: {key}")
        keys.add(key)
        result = entry["result"]
        if (
            set(result) - {"index"}
            != {"n", "passes", "score", "index_score", "complete", "critical", "bars_ok"}
            or not runs.valid_score(result)
            or not result["complete"]
            or not runs.valid_stamp(entry, key[2:])
        ):
            raise ValueError(f"Invalid measurement in checkpoint: {key}")
        if entry["role"] not in hashes or hashes[entry["role"]] != key[2:]:
            raise ValueError(f"Checkpoint has no matching published case and prompt for {key}")

    def store(role, model, result, at):
        ref = before["roles"][role]["results"][requirements["reference"]]
        counts = {r["n"] for r in (ref.get("runs") or {"": ref}).values()}
        if counts != {result["n"]}:
            raise ValueError(f"{role}: {model} has a different case count from its reference")
        daily.record(
            before,
            role,
            model,
            result,
            hashes[role],
            at,
            requirements["roles"][role],
            requirements["reference"],
        )

    journal.replay(checkpoint, before, hashes, store)
    return records.dump(before).encode()


def verify(resource, data_ref=PROTECTED, repo=common.ENGINE.parent):
    """Prove the resource at an explicit data revision, or the fetched protected tip."""
    tip = revision(repo, data_ref)
    protected = revision(repo, PROTECTED)
    revision(repo, BOOTSTRAP)
    history = git(repo, "rev-list", "--first-parent", protected).decode().splitlines()
    if (
        tip not in history
        or BOOTSTRAP not in history
        or history.index(tip) > history.index(BOOTSTRAP)
    ):
        if git(repo, "rev-parse", "--is-shallow-repository").strip() == b"true":
            raise HistoryUnavailable(
                "The protected measurement publishes require full data history."
            )
        raise ValueError(
            f"{data_ref} is outside the protected publication history from {BOOTSTRAP}"
        )
    frozen = git(repo, "show", f"{BOOTSTRAP}:{MEASURED}")
    verify_bootstrap(repo, frozen)
    proven = frozen
    commits = (
        git(
            repo,
            "log",
            "--first-parent",
            "--full-history",
            "--format=%H",
            "--reverse",
            f"{BOOTSTRAP}..{tip}",
            "--",
            MEASURED,
        )
        .decode()
        .splitlines()
    )
    requirements = common.requirements()
    receipts = []
    for commit in commits:
        parent = git(repo, "rev-parse", f"{commit}^").decode().strip()
        if git(repo, "show", f"{parent}:{MEASURED}") != proven:
            raise ValueError(f"{parent}: previous publication is not the proven measurement")
        checkpoint = json.loads(git(repo, "show", f"{parent}:{RESULTS}"))
        proven = replay(json.loads(proven), checkpoint, requirements)
        if proven != git(repo, "show", f"{commit}:{MEASURED}"):
            raise ValueError(f"{commit}: checkpoint {parent} does not reproduce the publication")
        receipts.append((parent, commit, len(checkpoint["results"])))
    if resource != proven:
        raise ValueError(f"Packaged measured.json differs from the proven data at {tip}")
    problems = derive.check_measured(json.loads(resource))
    if problems:
        raise ValueError("\n".join(problems))
    return receipts


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--data-ref", default=PROTECTED)
    cli.add_argument("--measured", type=Path, default=common.MEASURED)
    args = cli.parse_args()
    try:
        receipts = verify(args.measured.read_bytes(), args.data_ref)
    except HistoryUnavailable as err:
        print(f"History unavailable: {err}", file=sys.stderr)
        return 2
    except ValueError as err:
        print(f"Invalid measurement evidence: {err}", file=sys.stderr)
        return 1
    for parent, commit, count in receipts:
        print(f"{parent} -> {commit}: {count} journalled measurements")
    print(f"Verified {args.measured} against {args.data_ref} from {SOURCE} and {BOOTSTRAP}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
