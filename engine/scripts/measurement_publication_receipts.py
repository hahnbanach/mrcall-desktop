"""Reconstruct protected CHAT checkpoints from versioned synthetic case receipts."""

import hashlib
import io
import json
import zipfile
from decimal import Decimal, InvalidOperation

import measurement_common as common
import model_table_measured as measured
import model_table_results as results

PUBLICATION = "3231d7be5568862f116d6e2574bc3e5a702911c7"
FIXTURES = "engine/tests/fixtures/measurement/CHAT"
ARCHIVES = common.ENGINE / "tests/fixtures/measurement/publications/2026-12-07"
PUBLICATION_SOURCE = "976e8ff51f30d225886778e8c322eed5e4be2589"
PREVIOUS_SOURCE = "bea0026a41a0dd9af1b4f7a9df4e5fc8751cd8a3"


def require(condition, message):
    if not condition:
        raise ValueError(f"Invalid CHAT receipt: {message}")


def unique(items, field):
    index = {x[field]: x for x in items}
    require(len(index) == len(items), f"duplicate {field}")
    return index


def source_fixture(repo, ref, git):
    folder = f"{ref}:{FIXTURES}"
    data = git(repo, "show", f"{folder}/cases.json")
    cases = json.loads(data)["cases"]
    doc = json.loads(git(repo, "show", f"{folder}/requests.json"))
    requests = doc["requests"]
    pair = (hashlib.sha256(data).hexdigest(), common.prompt_sha256(requests, cases))
    require(pair == measured.key(doc), "fixture or captured request identity")
    by_id = unique(cases, "id")
    captured = unique(requests, "case_id")
    require(by_id.keys() == captured.keys(), "request coverage")
    return pair, {
        cid: (common.sha256_hex(common.canonical(case)), captured[cid])
        for cid, case in by_id.items()
    }


def authenticated_reports(directory, metadata):
    path = directory / f"{metadata['github_run']}.zip"
    require(path.is_file(), "missing source archive")
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == metadata["zip_sha256"], "archive digest")
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        require(archive.namelist() == ["chat-case-outcomes.json"], "archive contents")
        reports = json.loads(archive.read("chat-case-outcomes.json"))
    return unique([dict(report, model=report["arms"][0]) for report in reports], "model")


def check_recovery(entry, report, meta, sources, bindings, fresh, prior, spent):
    model = entry["model"]
    result = entry["result"]
    pair = measured.key(entry)
    recovery = result["chat_recovery"]
    declared = recovery.get("sources", [])
    first = sources[0]
    require(
        recovery["github_run"] == first["github_run"]
        and recovery["artifact_id"] == first["artifact_id"]
        and recovery["zip_sha256"] == first["zip_sha256"],
        "recovery source",
    )
    require(bool(declared) == ("destination_case_set_sha256" in recovery), "migration sources")
    if declared:
        require(
            declared
            == [
                {k: source[k] for k in ("github_run", "artifact_id", "ledger_run", "zip_sha256")}
                for source in sources
            ],
            "earlier artifact lineage",
        )
        require(
            recovery["prior_case_binding"] == bindings[(model, recovery["source_case_set_sha256"])]
            and recovery["destination_case_set_sha256"] == pair[0],
            "source or destination case binding",
        )
        if "superseded_case_binding" in recovery:
            require(
                recovery["superseded_case_binding"] == bindings[(model, "latest")],
                "superseded case binding",
            )
    require(
        recovery["model"] == model
        and recovery["index"] == result["index"]
        and recovery["index_score"] == result["index_score"]
        and Decimal(recovery["prior_spent_usd"]) == prior
        and Decimal(recovery["new_spent_usd"]) == spent
        and recovery["new_measurement"] == report["measurement"]
        and recovery["new_run"] == report["run"]
        and recovery["artifact_id"] == report["prior_artifact_id"]
        and recovery["zip_sha256"] == report["prior_zip_sha256"]
        and recovery.get("new_source_sha", meta["workflow_revision"]) == meta["workflow_revision"]
        and set(recovery.get("recovered_cases", [recovery.get("recovered_case")])) == fresh.keys(),
        "recovery or cumulative spend binding",
    )


def recompute(entries, manifests, fixtures, ledgers, directory):
    evidence = {}
    observations = {}
    charges = {}
    seen_runs = {}
    bindings = {}
    for meta in manifests:
        run = meta["ledger_run"]
        pair, cases = fixtures[meta["fixture_revision"]]
        reports = authenticated_reports(directory, meta)
        evidence[run] = reports
        ledger = ledgers[run]
        calls = unique([c for c in ledger["calls"] if c.get("role") == "CHAT"], "model")
        require(calls.keys() == reports.keys() and ledger["settled_at"], "ledger coverage")
        for model, report in reports.items():
            call = calls[model]
            spent = Decimal(call["spent_usd"])
            require(
                report["arms"] == [model]
                and report["mode"] == "live"
                and report["route"] == "openrouter"
                and measured.key(report) == pair
                and not report["issues"]
                and report["open_intents"] == []
                and report["cap_micro_usd"] == Decimal(call["bound_usd"]) * 1000000
                and report["accounting_micro_usd"]
                == {
                    "receipts": spent * 1000000,
                    "bounds_for_missing_receipts": 0,
                    "open_intents": 0,
                },
                "dispatch identity or charge",
            )
            previous = observations.get(model, {})
            valid = {cid: value for cid, value in previous.items() if value[0] == cases[cid]}
            fresh = unique(report["outcomes"], "case_id")
            require(fresh.keys() == cases.keys() - valid.keys(), "duplicate or missing case work")
            for cid, row in fresh.items():
                require(
                    row["case_sha256"] == cases[cid][0]
                    and row["arm"] == model
                    and row["repetition"] == row["attempt"] == 1,
                    "case identity",
                )
                if row["status"] == "scored":
                    score = {k: row[k] for k in ("label_match", "critical", "bars_ok")}
                    require(all(type(v) is bool for v in score.values()), "invalid verdict")
                    require(
                        row["request_hashes"]
                        and all(
                            len(bytes.fromhex(h)) == 32
                            for h in [*row["request_hashes"], row["answer_sha256"]]
                        ),
                        "response binding",
                    )
                    valid[cid] = cases[cid], score
                else:
                    require(row["status"] == "error", "unknown outcome")
            observations[model] = valid
            entry = entries.pop((run, model), None)
            require((entry is not None) == (valid.keys() == cases.keys()), "aggregate completeness")
            prior = charges.get(model, Decimal(0))
            charges[model] = prior + spent
            if entry is None:
                seen_runs.setdefault(model, []).append(meta)
                continue
            result = entry["result"]
            require(
                measured.key(entry) == pair
                and set(entry["case_ids"]) == cases.keys()
                and entry["measured_at"] == call["at"],
                "checkpoint identity",
            )
            recovery = result.get("chat_recovery")
            require(bool(recovery) == bool(previous), "recovery provenance missing")
            if recovery:
                check_recovery(entry, report, meta, seen_runs[model], bindings, fresh, prior, spent)
            rows = [
                {
                    "role": "CHAT",
                    "arm": model,
                    "case_id": cid,
                    "status": "scored",
                    "scoring": v[1],
                    "arm_score": result["index_score"],
                }
                for cid, v in valid.items()
            ]
            derived = measured.aggregate(rows, list(cases))
            require(all(result[k] == v for k, v in derived.items()), "aggregate mismatch")
            seen_runs.setdefault(model, []).append(meta)
            bindings[(model, pair[0])] = bindings[(model, "latest")] = entry["case_binding"]
    require(not entries, "missing source receipt")
    return evidence


# The protected journal retains earlier failed release attempts until
# publication prunes stale hashes. Bind its exact prefix before replay.
R5_PREDECESSOR = "f2b8950cde9a7cbd09edd0985374e28999d45a22"
R5_PUBLICATION = "58b538fde3ef9ab122f15a422aa677680ea35688"
R5_MANIFEST_SHA256 = "f89e8616c340cbc9dd06db7b7b77f058737181e21cdae95f3d38806f3efca1f2"
R5_PRIOR_SHA256 = "97fb9899dbd041ff81c157804845332d81d3af9243df81477e06b2657ac5ace9"
R5_WORKFLOW = "7d62ebde535323c68cdf2466ca88a8d90ee772bf"
R5_ARCHIVES = ARCHIVES.with_name("2026-12-14")
R5_REFERENCE = "moonshotai/kimi-k3"
R5_SONNET = "anthropic/claude-sonnet-5.5"
R5_INDEX = "openrouter_tau_bench_verified_airline_accuracy"
R5_CRITERIA = {
    "chat-04": "150a494cb21c66b78c37fdbe782b7180ea894d8689b606dc6e5eecbe0a35c95a",
    "chat-09": "93e59b20223511443d4be6971e54d2eca0dd808e773b05f3a03f01d34d6621f5",
}
R5_FAILED_SOURCES = (
    "1bfcd97b7907b392dbc52c34d112d6975d9c6ed1",
    "ed97fbc7662f68f162bacdaea7c49926ee741d4d",
)
R5_SOURCE = "2a6c0abf2b22b398ea80f15ecc57e2545b84337e"


def r5_manifests(prior, latest):
    path = R5_ARCHIVES / "runs.json"
    require(path.is_file(), "missing R5 publication manifest")
    manifest = path.read_bytes()
    require(hashlib.sha256(manifest).hexdigest() == R5_MANIFEST_SHA256, "R5 manifest digest")
    manifests = json.loads(manifest)
    require(len(manifests) == 2, "R5 source count")
    for field in ("github_run", "artifact_id", "ledger_run", "workflow_revision"):
        unique(manifests, field)
    first, last = manifests
    require(
        first["github_run"] == 49268054216
        and first["artifact_id"] == 16739924555
        and first["zip_sha256"] == R5_PRIOR_SHA256
        and first["workflow_revision"] == "dc4d9c8efbef656f930aba1d5086d6c638c45843"
        and first["ledger_run"] == prior["run"] == "2026-12-14T10:45:12Z"
        and last["workflow_revision"] == R5_WORKFLOW
        and last["ledger_run"] == latest["run"]
        and first["fixture_revision"] == last["fixture_revision"] == R5_SOURCE,
        "R5 publication sources",
    )
    return manifests


def r5_charges(prior, latest):
    require(
        len(prior["calls"]) == 1
        and prior["calls"][0]["kind"] == "measure"
        and prior["calls"][0]["model"] == R5_REFERENCE
        and prior["calls"][0]["outcome"] == "not completed: CHAT: not every case was scored"
        and Decimal(prior["calls"][0]["spent_usd"])
        == Decimal(prior["spent_usd"])
        == Decimal(prior["reserved_usd"])
        == Decimal("0.2514")
        and Decimal(prior["calls"][0]["bound_usd"]) == 2,
        "original CHAT charge",
    )
    calls = latest["calls"]
    require(
        [call["model"] for call in calls[-2:]] == [R5_REFERENCE, R5_SONNET]
        and all(call["outcome"] == "CHAT: passed" for call in calls[-2:])
        and (
            len(calls) == 2
            or (
                len(calls) == 3
                and calls[0]["kind"] == "smoke"
                and calls[0]["model"] == "xiaomi/mimo-v2.6-flash"
                and calls[0]["role"] is None
                and Decimal(calls[0]["bound_usd"]) <= Decimal("0.2")
            )
        ),
        "unexpected publisher work",
    )
    previous = Decimal(prior["spent_usd"])
    require(previous + Decimal(calls[-2]["bound_usd"]) <= 2, "cumulative K3 bound")
    total = Decimal(0)
    for call in calls:
        spent, bound = Decimal(call["spent_usd"]), Decimal(call["bound_usd"])
        require(0 < spent <= bound <= 2 and previous + total + bound <= 4, "publisher bound")
        total += spent
    require(
        total == Decimal(latest["spent_usd"]) == Decimal(latest["reserved_usd"]),
        "release settlement total",
    )


def r5_evidence(current, manifests, evidence):
    first, last = manifests
    original = evidence[first["ledger_run"]][R5_REFERENCE]
    fresh = evidence[last["ledger_run"]]
    recovered, sonnet = fresh[R5_REFERENCE], fresh[R5_SONNET]
    failure = unique(original["outcomes"], "case_id")["chat-09"]
    require(
        failure["status"] == "error"
        and failure.get("failure") == {"phase": "candidate", "category": "exception"}
        and set(failure)
        == {"arm", "case_id", "case_sha256", "repetition", "attempt", "status", "failure"}
        and [row["case_id"] for row in recovered["outcomes"]] == ["chat-09"]
        and recovered["run"] == sonnet["run"] != original["run"]
        and recovered["measurement"] != sonnet["measurement"]
        and not {"prior_artifact_id", "prior_zip_sha256"}.intersection(sonnet),
        "R5 recovery scope",
    )
    reference, challenger = (e["result"] for e in current)
    require(
        reference["chat_recovery"]
        == dict(
            github_run=first["github_run"],
            artifact_id=first["artifact_id"],
            zip_sha256=first["zip_sha256"],
            source_sha=first["workflow_revision"],
            protected_head=R5_PREDECESSOR,
            run=original["run"],
            measurement=original["measurement"],
            model=R5_REFERENCE,
            index=R5_INDEX,
            index_score=0.7485712857142858,
            recovered_case="chat-09",
            prior_spent_usd="0.2514",
            new_measurement=recovered["measurement"],
            new_run=recovered["run"],
            new_spent_usd=str(Decimal(recovered["accounting_micro_usd"]["receipts"]) / 1000000),
        )
        and reference.get("model_permaslug") is None
        and "chat_recovery" not in challenger
        and challenger["index"] == R5_INDEX
        and challenger["index_score"] == 0.788
        and challenger.get("model_permaslug") == R5_SONNET + "-20260928"
        and all(measured.judge(result, reference)["pass"] for result in (reference, challenger)),
        "R5 release identity or qualification",
    )
    for report in (original, recovered, sonnet):
        for row in report["outcomes"]:
            cid = row["case_id"]
            if cid in R5_CRITERIA and row["status"] == "scored":
                judge = row.get("assessment", {})
                require(
                    judge.get("model") == "openai/gpt-4o-2024-11-20"
                    and judge.get("transport") == "openrouter"
                    and judge.get("criterion_sha256") == R5_CRITERIA[cid]
                    and judge.get("matched") is True
                    and len(bytes.fromhex(judge.get("request_sha256", ""))) == 32
                    and len(row["request_hashes"]) >= 2
                    and judge.get("intent")
                    == f"CHAT|{row['arm']}|{cid}|r1#d{len(row['request_hashes']) - 1}",
                    "R5 semantic judgment",
                )


def r5_checkpoint(repo, commit, checkpoint, git):
    entries = results.check(checkpoint)["results"]
    pairs = {measured.key(e) for e in entries if e["role"] == "CHAT"}
    if not R5_PUBLICATION or commit != R5_PUBLICATION:
        require(
            len(pairs) <= 1 and not any("chat_recovery" in e["result"] for e in entries),
            "unverified CHAT publication",
        )
        return checkpoint
    require(
        checkpoint == json.loads(git(repo, "show", f"{commit}^:v1/results.json")),
        "protected journal mismatch",
    )
    active, cases = source_fixture(repo, R5_SOURCE, git)
    require(active in pairs, "unrecognized mixed CHAT journal")
    original = json.loads(git(repo, "show", f"{R5_PREDECESSOR}:v1/results.json"))["results"]
    require(
        len(original) == len(R5_FAILED_SOURCES) and entries[: len(original)] == original,
        "changed protected CHAT history",
    )
    before = json.loads(git(repo, "show", f"{R5_PREDECESSOR}:v1/ledger.json"))["months"]["2026-12"]
    after = json.loads(git(repo, "show", f"{commit}:v1/ledger.json"))["months"]["2026-12"]
    require(after[:-1] == before, "changed protected charges")
    ledgers = unique(after, "run")
    current = entries[len(original) :]
    require(
        len(current) == 2
        and len({e["run"] for e in current}) == 1
        and current[0]["run"] == after[-1]["run"]
        and [e["model"] for e in current] == [R5_REFERENCE, R5_SONNET],
        "missing or mixed release arms",
    )
    require(current[0]["result"]["passes"] == len(cases) == 11, "reference floor")
    expected = [source_fixture(repo, ref, git) for ref in R5_FAILED_SOURCES] + [(active, cases)] * 2
    for entry, (pair, fixture) in zip(original + current, expected, strict=True):
        results.validate_cases(entry)
        require(
            entry["role"] == "CHAT"
            and measured.key(entry) == pair
            and set(entry.get("case_ids", [])) == fixture.keys()
            and entry.get("case_binding") == results.case_binding(entry),
            "case identity",
        )
        row = ledgers.get(entry["run"], {})
        calls = [
            c
            for c in row.get("calls", [])
            if c.get("kind") == "measure"
            and c.get("role") == "CHAT"
            and c.get("model") == entry["model"]
        ]
        require(
            row.get("settled_at")
            and len(calls) == 1
            and calls[0]["at"] == entry["measured_at"]
            and 0 < Decimal(calls[0]["spent_usd"]) <= Decimal(calls[0]["bound_usd"]),
            "missing CHAT settlement",
        )
    prior, latest = after[-2:]
    r5_charges(prior, latest)
    manifests = r5_manifests(prior, latest)
    observed = {(e["run"], e["model"]): e for e in current}
    evidence = recompute(observed, manifests, {R5_SOURCE: (active, cases)}, ledgers, R5_ARCHIVES)
    r5_evidence(current, manifests, evidence)
    return {**checkpoint, "results": current}


def verified_checkpoint(repo, commit, checkpoint, git, directory=ARCHIVES):
    if commit != PUBLICATION:
        try:
            return r5_checkpoint(repo, commit, checkpoint, git)
        except (
            KeyError,
            IndexError,
            TypeError,
            AttributeError,
            InvalidOperation,
            zipfile.BadZipFile,
        ) as err:
            raise ValueError(f"Invalid CHAT receipt: malformed evidence ({err})") from err
    manifest = (directory / "runs.json").read_bytes()
    require(
        hashlib.sha256(manifest).hexdigest()
        == "5de9192fc620b847923c1563825e10c9098cc87eb24bc7bf5b4e9cace0aefdae",
        "altered publication manifest",
    )
    manifests = json.loads(manifest)
    unique(manifests, "github_run")
    unique(manifests, "artifact_id")
    by_run = unique(manifests, "ledger_run")
    fixtures = {
        ref: source_fixture(repo, ref, git)
        for ref in {PREVIOUS_SOURCE, *(m["fixture_revision"] for m in manifests)}
    }
    ledger = json.loads(git(repo, "show", f"{commit}:v1/ledger.json"))
    ledgers = unique(ledger["months"]["2026-12"], "run")
    observed = {}
    selected = []
    active = fixtures[PUBLICATION_SOURCE][0]
    native = json.loads(git(repo, "show", f"{PUBLICATION}^:v1/results.json"))
    require(checkpoint == native, "protected observation journal mismatch")
    for entry in checkpoint["results"]:
        results.validate_cases(entry)
        require(
            results.case_binding(entry) == entry.get("case_binding"), "missing native case binding"
        )
        if entry["role"] == "CHAT":
            ref = by_run.get(entry["run"], {}).get("fixture_revision", PREVIOUS_SOURCE)
            pair, cases = fixtures[ref]
            require(
                measured.key(entry) == pair
                and set(entry["case_ids"]) == cases.keys()
                and results.case_binding(entry) == entry["case_binding"],
                "historical identity",
            )
            calls = [
                c
                for c in ledgers[entry["run"]]["calls"]
                if c.get("model") == entry["model"]
                and c.get("role") == "CHAT"
                and c["kind"] == "measure"
                and c["at"] == entry["measured_at"]
            ]
            require(
                len(calls) == 1
                and 0 < Decimal(calls[0]["spent_usd"]) <= Decimal(calls[0]["bound_usd"]),
                "missing original charge",
            )
            if entry["run"] in by_run:
                key = (entry["run"], entry["model"])
                require(key not in observed, "duplicate aggregate")
                observed[key] = entry
            if pair != active:
                continue
        selected.append(entry)
    recompute(observed, manifests, fixtures, ledgers, directory)
    return {**checkpoint, "results": selected}
