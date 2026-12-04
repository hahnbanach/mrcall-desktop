"""Preserve an otherwise empty direct ranking from its qualified, release-bound incumbent."""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import defaultdict
from datetime import datetime
from decimal import Decimal

import resolve_models as rm

FILE = "direct-coverage.json"
CUTOVER = "ce4dea1339d44fb178fa6750ed2061a9b68f40d3"
CUTOVER_TABLE = "dce0276c7cc81669ba4693c18f68d04bb5e1911b0cd333aa66107adf43ec1bd9"
CAPTURE = rm.ENGINE / "tests/fixtures/llm/resolver-2026-10-02"
impute = rm.resolver.impute


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def finite_score(row, field):
    value = rm.candidates.score(row.get(field))
    return value if value is not None and math.isfinite(value) else None


def heads(table):
    for preset, body in table["presets"].items():
        for role, columns in body["roles"].items():
            ranked = columns["anthropic_ranking"]
            if ranked:
                yield f"{preset}/{role}", ranked[0]


def qualification(body, model, hashes):
    result = body.get("results", {}).get(model, {})
    if not (
        hashes
        and date(result.get("measured_at"))
        and result.get("pass") is True
        and result.get("complete") is True
        and result.get("critical") is False
        and result.get("bars_ok") is True
        and result.get("n", 0) > 0
    ):
        return None
    if tuple(result.get(k) for k in ("case_set_sha256", "prompt_sha256")) != tuple(hashes):
        return None
    return result


def valid_airline(row, slug):
    return (
        isinstance(row, dict)
        and row.get("source") == "openrouter"
        and row.get("benchmark_type") == impute.AIRLINE_BENCHMARK
        and row.get("model_permaslug") == slug
        and (score := finite_score(row, "accuracy")) is not None
        and 0 <= score <= 1
        and date(row.get("as_of")) is not None
    )


def bind_chat(proof, result, previous):
    stamp = digest(result)
    if previous and previous["qualification_sha256"] == stamp:
        measured = previous.get("measurement_airline", previous["airline"])
        if measured != proof["airline"]:
            proof = {**proof, "measurement_airline": measured}
    proof = {**proof, "qualification_sha256": stamp}
    return {**proof, "binding": digest(proof)}


class Observations:
    def __init__(self, sources, req):
        self.as_of = sources["benchmarks_as_of"]
        self.slugs = defaultdict(list)
        self.records = defaultdict(list)
        self.slug_ids = defaultdict(set)
        self.airline = impute.airline_accuracy(sources["benchmarks"])
        for row in sources["catalogue"]:
            if not isinstance(row, dict) or not isinstance(row.get("id"), str):
                continue
            model, slug = row["id"], row.get("canonical_slug")
            if rm.candidates.is_variant(model, req["common"]) or not isinstance(slug, str):
                continue
            self.slugs[model].append(slug)
            self.slug_ids[slug].add(model)
        for row in sources["benchmarks"]:
            if isinstance(row, dict) and row.get("source") == impute.SCORE_SOURCE:
                self.records[row.get("model_permaslug")].append(row)

    def slug(self, model):
        values = self.slugs[model]
        if (
            len(values) == 1
            and re.search(r"-[0-9]{8}$", values[0])
            and self.slug_ids[values[0]] == {model}
        ):
            return values[0]
        return None

    def observe(self, model, direct_id, index, result, measured_release):
        field = impute.INDEX_FIELDS.get(index)
        slug = self.slug(model)
        records = self.records.get(slug, ())
        if (
            not slug
            or slug != measured_release
            or len(records) != 1
            or field is None
            or date(self.as_of) is None
        ):
            return None
        row = records[0]
        score = finite_score(row, field)
        if score is None or score != result.get("index_score"):
            return None
        return dict(
            model=model,
            direct_id=direct_id,
            index=index,
            as_of=self.as_of,
            record=row,
            qualification_sha256=digest(result),
        )

    def observe_airline(self, slug):
        score = self.airline.get(slug)
        if slug and score is not None and date(self.as_of):
            return dict(
                source="openrouter",
                benchmark_type=impute.AIRLINE_BENCHMARK,
                model_permaslug=slug,
                accuracy=score,
                as_of=self.as_of,
            )


def historical(branch, req, current):
    if branch._git("log", "-1", "--format=%H", "HEAD", "--", "v1/table.json").strip() != CUTOVER:
        raise RuntimeError("The direct-coverage migration requires the exact protected decision")
    table = json.loads(branch._git("show", f"{CUTOVER}^:v1/table.json"))
    measured = json.loads(branch._git("show", f"{CUTOVER}^:v1/measured.json"))
    raw = rm.read_sources(CAPTURE, req)
    expected = {
        "catalogue": "8b9314b20bdcea3f3432e147f94bde5bf525fe40977cd64bbcdfcba5ca5bbfe1",
        "benchmarks": "2dee348e9b51f6399cc0070601b4d0bfec6e29b4537893feaa691fb4adaa02ab",
    }
    if any(hashlib.sha256(raw[name]).hexdigest() != sha for name, sha in expected.items()):
        raise RuntimeError("The direct-coverage migration requires the original benchmark capture")
    evidence = Observations(rm.resolver.read(req, raw), req)
    occupied = dict(heads(current))
    cells = {}
    for key, entry in heads(table):
        if key in occupied:
            continue
        _, role = key.split("/")
        body = measured["roles"][role]
        pair = (body["case_set_sha256"], body["prompt_sha256"])
        result = qualification(body, entry["id"], pair)
        if result:
            proof = evidence.observe(
                entry["id"],
                entry["direct_id"],
                req["roles"][role]["index"],
                result,
                result.get("model_permaslug", evidence.slug(entry["id"])),
            )
            if proof:
                cells[key] = proof
    return cells


class Coverage:
    def __init__(self, rec, sources, result, edges):
        self.observed = Observations(sources, rec["req"])
        self.published_measurement = rec["measured.json"] or rec["build measured.json"]
        self.migration = False
        self.previous_chat = {}
        table = rec["table"]
        raw = rec["published"].get(FILE)
        if raw is not None:
            try:
                data = json.loads(raw)
            except (ValueError, UnicodeDecodeError) as err:
                raise RuntimeError(f"Invalid {FILE}: {err}") from err
            if (
                not isinstance(data, dict)
                or data.get("schema") != 1
                or not isinstance(data.get("cells"), dict)
                or data.get("table_version") != table["version"]
            ):
                raise RuntimeError("Direct coverage belongs to a different protected table")
            self.previous = data["cells"]
            incumbents = dict(heads(table))
            self.previous_chat = self._read_chat(data.get("chat_cells", {}), incumbents)
            for key, evidence in self.previous.items():
                if not (
                    isinstance(evidence, dict)
                    and isinstance(evidence.get("record"), dict)
                    and evidence["record"].get("source") == impute.SCORE_SOURCE
                    and isinstance(evidence["record"].get("model_permaslug"), str)
                    and evidence.get("index") in impute.INDEX_FIELDS
                    and date(evidence.get("as_of"))
                    and isinstance(evidence.get("qualification_sha256"), str)
                    and re.fullmatch(r"[a-f0-9]{64}", evidence["qualification_sha256"])
                ):
                    raise RuntimeError(f"Invalid direct coverage evidence: {key}")
                entry = incumbents.get(key)
                if entry is None or entry != {
                    "id": evidence.get("model"),
                    "direct_id": evidence.get("direct_id"),
                }:
                    raise RuntimeError(
                        f"Direct coverage has no matching published incumbent: {key}"
                    )
        elif table["version"] == CUTOVER_TABLE:
            if edges.historical is None:
                raise RuntimeError(
                    "The direct-coverage migration requires protected decision history"
                )
            self.previous = edges.historical(rec["req"], table)
            self.migration = True
        else:
            self.previous = {}
        kept, _ = rm.candidates.screen(sources["catalogue"], sources["endpoints"], rec["req"])
        self.unscored = {c["id"]: c for c in kept if c["id"] in result["unscored"]}

    def _read_chat(self, cells, incumbents):
        if not isinstance(cells, dict):
            raise RuntimeError("Invalid direct CHAT evidence")
        for key, proof in cells.items():
            incumbent = incumbents.get(key)
            if not (key.endswith("/CHAT") and incumbent and isinstance(proof, dict)):
                raise RuntimeError(f"Invalid direct CHAT evidence: {key}")
            row, airline = proof.get("record"), proof.get("airline")
            measured = proof.get("measurement_airline", airline)
            model = incumbent["id"]
            body = self.published_measurement["roles"]["CHAT"]
            hashes = (body["case_set_sha256"], body["prompt_sha256"])
            result = qualification(body, model, hashes)
            if not (
                isinstance(row, dict)
                and row.get("source") == impute.SCORE_SOURCE
                and isinstance(row.get("model_permaslug"), str)
                and valid_airline(airline, row["model_permaslug"])
                and valid_airline(measured, row["model_permaslug"])
                and date(proof.get("as_of"))
                and proof.get("model") == model
                and proof.get("direct_id") == incumbent["direct_id"]
                and result
                and result.get("model_permaslug") == row["model_permaslug"]
                and result.get("index") == impute.AIRLINE_ACCURACY
                and result.get("index_score") == measured["accuracy"]
                and proof.get("qualification_sha256") == digest(result)
                and proof.get("binding") == digest({k: v for k, v in proof.items() if k != "binding"})
            ):
                raise RuntimeError(f"Invalid direct CHAT evidence: {key}")
        return cells

    def _chat_receipt(self, key, model):
        prior = self.previous_chat.get(key)
        if prior and prior["model"] == model:
            return prior
        return next((p for p in self.previous_chat.values() if p["model"] == model), None)

    def chat_candidates(self, ctx):
        rule = ctx["req"]["roles"].get("CHAT", {})
        if rule.get("index") != impute.AIRLINE_ACCURACY or not ctx["hashes"].get("CHAT"):
            return {}
        originals = defaultdict(dict)
        for key in (*ctx["direct_incumbents"], *self.previous_chat):
            prior = self.previous_chat.get(key) or self.previous[key]
            history = {name: prior[name] for name in ("model", "direct_id", "as_of", "record")}
            originals[prior["model"]][digest(history)] = history
        candidates = {}
        for preset in ctx["req"]["presets"]:
            key = f"{preset}/CHAT"
            if not ctx["table"]["presets"].get(preset, {}).get("roles", {}).get("CHAT", {}).get(
                "anthropic_ranking"
            ):
                continue
            ready = []
            for model, records in originals.items():
                c, slug = self.unscored.get(model), self.observed.slug(model)
                airline = self.observed.observe_airline(slug)
                if not c or not airline or len(records) != 1:
                    continue
                prior = next(iter(records.values()))
                row = prior["record"]
                if (
                    row["model_permaslug"] != slug
                    or self.observed.records.get(slug)
                    or not self.observed_by_today(prior)
                    or any(
                        finite_score(row, impute.INDEX_FIELDS[index]) is None
                        for index in ctx["req"]["common"]["required_scores"]
                    )
                    or not self._admitted(c, prior, preset, ctx)
                ):
                    continue
                scores = {index: finite_score(row, field) for index, field in impute.INDEX_FIELDS.items()}
                scores[impute.AIRLINE_ACCURACY] = airline["accuracy"]
                ready.append(
                    {
                        **c, "scores": scores, "imputed": {},
                        "chat_proof": {**prior, "airline": airline},
                        "previous_chat": self._chat_receipt(key, model),
                    }
                )
            if ready or key in self.previous_chat or "CHAT" in ctx.get("release_roles", ()):
                candidates[preset] = ready
        return candidates

    def chat_incumbent_matches(self, preset, c, ctx):
        prior = self._chat_receipt(f"{preset}/CHAT", c["id"])
        if not prior:
            return True
        slug = self.observed.slug(c["id"])
        row = prior["record"]
        fields = [impute.INDEX_FIELDS[index] for index in ctx["req"]["common"]["required_scores"]]
        return (
            slug == row["model_permaslug"]
            and self.observed.observe_airline(slug) is not None
            and self.observed_by_today(prior)
            and self._admitted(c, prior, preset, ctx)
            and all(
                finite_score(current, field) == finite_score(row, field)
                for current in self.observed.records.get(slug, ())
                for field in fields
            )
        )

    def for_measurement(self, key, ctx):
        prior = self.previous.get(key)
        if not prior:
            return None
        preset, role = key.split("/")
        rule = ctx["req"]["roles"].get(role)
        if not rule or preset not in ctx["req"]["presets"]:
            return None
        model = prior["model"]
        c = self.unscored.get(model)
        row = prior["record"]
        slug = self.observed.slug(model)
        if (
            not c
            or not slug
            or row.get("model_permaslug") != slug
            or self.observed.records.get(slug)
        ):
            return None
        field = impute.INDEX_FIELDS.get(rule["index"])
        value = finite_score(row, field)
        if (
            row.get("source") != impute.SCORE_SOURCE
            or rule["index"] != prior["index"]
            or value is None
            or not self.observed_by_today(prior)
            or any(
                finite_score(row, impute.INDEX_FIELDS[k]) is None
                for k in ctx["req"]["common"]["required_scores"]
            )
        ):
            return None
        body = self.published_measurement["roles"][role]
        pair = (body["case_set_sha256"], body["prompt_sha256"])
        passed = qualification(body, model, pair)
        if (
            not passed
            or digest(passed) != prior["qualification_sha256"]
            or passed.get("model_permaslug", slug) != slug
            or passed["index_score"] != value
            or passed.get("index", body.get("index", rule["index"])) != rule["index"]
        ):
            return None
        if not self._admitted(c, prior, preset, ctx):
            return None
        scores = {index: finite_score(row, field) for index, field in impute.INDEX_FIELDS.items()}
        return {**c, "scores": scores, "imputed": {}}

    def _admitted(self, c, prior, preset, ctx):
        direct, model = c["direct_id"], c["id"]
        snap = ctx["snapshot"]
        route = snap["direct"].get(direct)
        endpoints = snap["models"][model]["endpoints"] or []
        cap = Decimal(str(ctx["req"]["presets"][preset]["ceiling"]))
        return not (
            direct != prior["direct_id"]
            or not route
            or route["catalogue_id"] != model
            or not any(e["tag"] == rm.candidates.DIRECT_TAG for e in endpoints)
            or route["pricing"]["input"] is None
            or route["pricing"]["output"] is None
            or Decimal(route["pricing"]["input"]) <= 0
            or not 0 < Decimal(route["pricing"]["output"]) <= cap
            or c["price"] > cap
        )

    def candidate(self, key, ctx):
        candidate = ctx["direct_incumbents"].get(key)
        if not candidate:
            return None
        _, role = key.split("/")
        prior = self.previous[key]
        body = ctx["measured"]["roles"][role]
        hashes = ctx["hashes"][role]
        if not hashes or tuple(hashes) != (body["case_set_sha256"], body["prompt_sha256"]):
            return None
        result = qualification(body, candidate["id"], hashes)
        if not result or result.get("index_score") != candidate["scores"][prior["index"]]:
            return None
        if digest(result) != prior["qualification_sha256"]:
            original = self.published_measurement["roles"][role]
            if (
                tuple(hashes) == (original["case_set_sha256"], original["prompt_sha256"])
                or result.get("model_permaslug") != prior["record"]["model_permaslug"]
                or result.get("index") != prior["index"]
            ):
                return None
        rule = ctx["req"]["roles"][role]
        return candidate if rm.resolver.qualifies(rule, body, candidate) else None

    def observed_by_today(self, prior):
        historical = date(prior.get("as_of"))
        today = date(self.observed.as_of)
        return historical is not None and today is not None and historical <= today

    def publication(self, ctx, table):
        cells = {}
        chat = {}
        for key, entry in heads(table):
            preset, role = key.split("/")
            model, direct_id = entry["id"], entry["direct_id"]
            body = ctx["measured"]["roles"][role]
            result = qualification(body, model, ctx["hashes"][role])
            if not result:
                continue
            if role == "CHAT":
                group = ctx.get("direct_chat", {}).get(preset, ())
                for candidate in group:
                    if candidate["id"] == model and chat_qualification(
                        candidate, body, ctx["hashes"][role]
                    ):
                        chat[key] = bind_chat(
                            candidate["chat_proof"], result, candidate["previous_chat"]
                        )
                prior_chat = self._chat_receipt(key, model)
                if (
                    key not in chat
                    and prior_chat
                    and prior_chat["qualification_sha256"] == digest(result)
                ):
                    airline = self.observed.observe_airline(self.observed.slug(model))
                    if airline:
                        proof = {k: prior_chat[k] for k in ("model", "direct_id", "as_of", "record")}
                        chat[key] = bind_chat({**proof, "airline": airline}, result, prior_chat)
            release = result.get("model_permaslug")
            prior = self.previous.get(key)
            if (
                release is None
                and prior
                and prior["model"] == model
                and digest(result) == prior["qualification_sha256"]
            ):
                release = prior["record"]["model_permaslug"]
            current = self.observed.observe(
                model, direct_id, ctx["req"]["roles"][role]["index"], result, release
            )
            if current:
                cells[key] = current
            elif (candidate := self.candidate(key, ctx)) and candidate["id"] == model:
                cells[key] = {**self.previous[key], "qualification_sha256": digest(result)}
        evidence = {"schema": 1, "table_version": table["version"], "cells": cells}
        if chat:
            evidence["chat_cells"] = chat
        return evidence


def chat_qualification(candidate, body, hashes):
    if not hashes or tuple(hashes) != (body["case_set_sha256"], body["prompt_sha256"]):
        return None
    result = qualification(body, candidate["id"], hashes)
    observed = candidate["chat_proof"]["airline"]
    prior = candidate["previous_chat"]
    if (
        result
        and result.get("model_permaslug") == observed["model_permaslug"]
        and result.get("index") == impute.AIRLINE_ACCURACY
        and (
            result.get("index_score") == observed["accuracy"]
            or (prior and prior["qualification_sha256"] == digest(result))
        )
    ):
        return result


def date(value):
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed if parsed.utcoffset() is not None else None
    except (ValueError, AttributeError):
        return None
