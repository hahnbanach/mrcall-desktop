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


class Observations:
    def __init__(self, sources, req):
        self.as_of = sources["benchmarks_as_of"]
        self.slugs = defaultdict(list)
        self.records = defaultdict(list)
        self.slug_ids = defaultdict(set)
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
        direct = c["direct_id"]
        snap = ctx["snapshot"]
        route = snap["direct"].get(direct)
        endpoints = snap["models"][model]["endpoints"] or []
        cap = Decimal(str(ctx["req"]["presets"][preset]["ceiling"]))
        if (
            direct != prior["direct_id"]
            or not route
            or route["catalogue_id"] != model
            or not any(e["tag"] == rm.candidates.DIRECT_TAG for e in endpoints)
            or route["pricing"]["input"] is None
            or route["pricing"]["output"] is None
            or Decimal(route["pricing"]["input"]) <= 0
            or not 0 < Decimal(route["pricing"]["output"]) <= cap
            or c["price"] > cap
        ):
            return None
        scores = {index: finite_score(row, field) for index, field in impute.INDEX_FIELDS.items()}
        return {**c, "scores": scores, "imputed": {}}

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
        for key, entry in heads(table):
            _, role = key.split("/")
            model, direct_id = entry["id"], entry["direct_id"]
            body = ctx["measured"]["roles"][role]
            result = qualification(body, model, ctx["hashes"][role])
            if not result:
                continue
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
        return {"schema": 1, "table_version": table["version"], "cells": cells}


def date(value):
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed if parsed.utcoffset() is not None else None
    except (ValueError, AttributeError):
        return None
