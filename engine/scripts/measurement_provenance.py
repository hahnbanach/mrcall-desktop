"""Reproduce the measured resource offline from the frozen source and protected data history."""

from __future__ import annotations

import argparse
import copy
import json
import re
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

import derive_thresholds as derive
import measurement_common as common
import measurement_publication_receipts as receipts_of
import measurement_runs as runs
import model_table_decide as decide
import model_table_measured as daily
import model_table_records as records
import model_table_results as journal

SOURCE = "08858d1f4b83e822eca35094834ad88961715fc5"
BOOTSTRAP = "8087fbf29eedd6b9861e4e8dd237f377b7f7f910"
PROTECTED = "refs/remotes/origin/model-table"
MEASURED = "v1/measured.json"
RESULTS = "v1/results.json"
RAW_FIELDS = {"n", "passes", "score", "index_score", "complete", "critical", "bars_ok"}
OPTIONAL_RAW_FIELDS = {"index", "model_permaslug"}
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
            [
                sys.executable,
                "-E",
                "-c",
                "import runpy; runpy.run_path('scripts/derive_thresholds.py', run_name='__main__')",
                "--plan",
                PLAN,
                "--out",
                str(output),
            ],
            check=True,
            cwd=clone / "engine",
            stdout=subprocess.PIPE,
        )
        if output.read_bytes() != frozen:
            raise ValueError(
                f"{SOURCE} derivation differs from the protected bootstrap {BOOTSTRAP}"
            )


def valid_release(slug):
    if not isinstance(slug, str):
        return False
    match = re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*-([0-9]{8})", slug)
    if not match:
        return False
    try:
        date.fromisoformat(match[1])
    except ValueError:
        return False
    return True


def replay(
    before,
    checkpoint,
    requirements,
    table=None,
    possible_pool=None,
    ranked_pool=None,
    *,
    validated_recovery=False,
):
    """Replay the paid observations and promote complete remeasurements using the native gate."""
    optional = OPTIONAL_RAW_FIELDS | ({"chat_recovery"} if validated_recovery else set())
    least = None
    if ranked_pool is not None and ranked_pool != possible_pool:
        least = replay(
            copy.deepcopy(before),
            checkpoint,
            requirements,
            table,
            ranked_pool,
            validated_recovery=validated_recovery,
        )
    journal.check(checkpoint)
    keys = set()
    hashes = {}
    reference = requirements["reference"]
    for entry in checkpoint["results"]:
        key = journal.key(entry)
        if key in keys:
            raise ValueError(f"Duplicate measurement in checkpoint: {key}")
        keys.add(key)
        model, role = key[:2]
        pair = key[2:]
        result = entry["result"]
        if (
            set(result) - optional != RAW_FIELDS
            or ("model_permaslug" in result and not valid_release(result["model_permaslug"]))
            or not runs.valid_score(result)
            or not result["complete"]
            or not runs.valid_stamp(entry, pair)
            or any(len(h) != 64 or set(h) - set("0123456789abcdef") for h in pair)
        ):
            raise ValueError(f"Invalid measurement in checkpoint: {key}")
        body = before["roles"].get(role)
        if body is None:
            raise ValueError(f"Unknown checkpoint role: {role}")
        if hashes.setdefault(role, pair) != pair:
            raise ValueError(f"Ambiguous case and prompt identities for {role}")
        for place in (body, daily.staged(before, role, pair) or {}):
            held = place.get("results", {}).get(model)
            if (
                held
                and daily.result_key(place, held) == pair
                and held.get("measured_at") == entry["measured_at"]
            ):
                raw = {k: v for k, v in held.items() if k in RAW_FIELDS | optional}
                if records.dump(raw) != records.dump(result):
                    raise ValueError(f"Conflicting measurement at {entry['measured_at']}: {key}")

    def store(role, model, result, at):
        body, pair = before["roles"][role], hashes[role]
        stage = daily.staged(before, role, pair)
        ref = (stage or {}).get("results", {}).get(reference)
        if ref is None and pair[0] == body["case_set_sha256"]:
            ref = body["results"][reference]
        if ref is not None:
            counts = {r["n"] for r in (ref.get("runs") or {"": ref}).values()}
            if counts != {result["n"]}:
                raise ValueError(f"{role}: {model} has a different case count from its reference")
        rule = requirements["roles"][role]
        try:
            place, _ = daily.record(before, role, model, result, pair, at, rule, reference)
        except daily.Unjudgeable as err:
            raise ValueError(
                f"no matching published case and prompt or staged reference: {err}"
            ) from err
        if place == "stage" and table is not None:
            ctx = {
                "measured": before,
                "reference": reference,
                "hashes": hashes,
                "table": table,
                "pool": [{"id": model} for model in possible_pool],
            }
            if decide.remeasured(ctx, role):
                daily.swap(before, role, rule, reference)

    journal.replay(checkpoint, before, hashes, store)
    proven = records.dump(before).encode()
    if least is not None and least != proven:
        raise HistoryUnavailable(
            "The original eligible model pool is needed to prove the remeasurement gate"
        )
    return proven


def publication_context(repo, parent, commit):
    table = json.loads(git(repo, "show", f"{parent}:v1/table.json"))
    published = json.loads(git(repo, "show", f"{commit}:v1/table.json"))
    snapshot = json.loads(git(repo, "show", f"{commit}:v1/snapshot.json"))
    ranked = {
        row["id"]
        for preset in published["presets"].values()
        for role in preset["roles"].values()
        for column in decide.COLUMNS
        for row in role[column]
    }
    possible = snapshot["models"].keys()
    if not ranked <= possible:
        raise ValueError(f"{commit}: ranked models missing from the published catalogue")
    return table, possible, ranked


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
        observation_count = len(checkpoint["results"])
        checkpoint = receipts_of.verified_checkpoint(repo, commit, checkpoint, git)
        before = json.loads(proven)
        changed_hashes = any(
            daily.key(before["roles"][e["role"]]) != (e["case_set_sha256"], e["prompt_sha256"])
            for e in journal.check(checkpoint)["results"]
            if e["role"] in before["roles"]
        )
        context = publication_context(repo, parent, commit) if changed_hashes else ()
        proven = replay(
            before,
            checkpoint,
            requirements,
            *context,
            validated_recovery=commit in (receipts_of.PUBLICATION, receipts_of.R5_PUBLICATION),
        )
        if proven != git(repo, "show", f"{commit}:{MEASURED}"):
            raise ValueError(f"{commit}: checkpoint {parent} does not reproduce the publication")
        receipts.append((parent, commit, observation_count))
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
