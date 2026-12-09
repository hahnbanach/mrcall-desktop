"""Issue local choices for one independent evaluation of a company answer."""

from collections import defaultdict


def issue(packet):
    options = {}
    index = 0
    for oid, need in packet["needs"].items():
        choices = {}
        for uid, unit in packet["units"].items():
            ids = unit["spans"]
            source = packet["sources"][packet["passages"][ids[0]]["source"]]
            anchors = []
            voices = {
                (packet["passages"][p]["voice"], packet["passages"][p].get("speaker")) for p in ids
            }
            if (
                need in ("practice", "unspecified")
                and len(voices) == 1
                and source["tool"]
                in (
                    "read_email",
                    "read_document",
                    "read_company_project",
                )
            ):
                anchors = [p for p in ids if packet["passages"][p]["voice"] != "unestablished"]
            for anchor in [*anchors, None]:
                index += 1
                choices[f"A{index}"] = [uid, anchor or "scoped"]
        options[oid] = choices
    return options


def allowed_passages(packet, uid, anchor):
    passages = packet["passages"]
    source = passages[packet["units"][uid]["spans"][0]]["source"]
    return tuple(
        p
        for p, v in passages.items()
        if v["source"] == source
        and (
            anchor == "scoped"
            or (v["voice"], v.get("speaker"))
            == (passages[anchor]["voice"], passages[anchor].get("speaker"))
        )
    )


def can_cover(packet, oid, choice):
    uid, anchor = packet["options"][oid][choice]
    if packet["needs"][oid] == "practice" and anchor == "scoped":
        return False
    ids = packet["units"][uid]["spans"]
    voices = {(packet["passages"][p]["voice"], packet["passages"][p].get("speaker")) for p in ids}
    return len(voices) == 1 and next(iter(voices))[0] != "unestablished"


def response_schema(packet, record, array):
    def enum(values):
        return {"type": "string", "enum": list(values)}

    rows, definitions = {}, {}
    for oid, choices in packet["options"].items():
        variants = [record({"state": enum(["missing"])})]
        registered = {}
        for state in ("partial", "covered"):
            eligible = tuple(k for k in choices if state == "partial" or can_cover(packet, oid, k))
            if not eligible:
                continue
            if eligible not in registered:
                key = f"{oid}_{state}"
                registered[eligible] = {"$ref": f"#/$defs/{key}"}
                domains = defaultdict(list)
                for k in eligible:
                    domains[allowed_passages(packet, *choices[k])].append(k)
                alternatives = [enum(eligible)]
                for evidence, keys in domains.items():
                    alternatives.append(
                        record(
                            {
                                "choice": enum(keys),
                                "text": {"type": "string"},
                                "anchor": enum(evidence),
                                "support": array(enum(evidence)),
                            }
                        )
                    )
                definitions[key] = {"anyOf": alternatives}
            item = registered[eligible]
            variants.append(record({"state": enum([state]), "first": item, "also": array(item)}))
        rows[oid] = {"anyOf": variants}
    if packet.get("prior"):
        rows["withdraw"] = array(enum(packet["prior"]))
    return {**record(rows), "$defs": definitions}


def decode(packet, raw, candidates):
    if not isinstance(raw, dict) or set(raw) != set(packet["options"]) | (
        {"withdraw"} if packet.get("prior") else set()
    ):
        return None
    withdrawals = raw.get("withdraw", [])
    if not isinstance(withdrawals, list) or not all(
        isinstance(k, str) and k in packet.get("prior", []) for k in withdrawals
    ):
        return None
    decisions = {}
    complete = []
    usable = False
    invalid = False
    for oid, choices in packet["options"].items():
        row = raw[oid]
        if row == {"state": "missing"}:
            usable = True
            continue
        if (
            not isinstance(row, dict)
            or set(row) != {"state", "first", "also"}
            or row["state"] not in ("covered", "partial")
            or not isinstance(row["also"], list)
            or len(row["also"]) >= len(candidates)
        ):
            invalid = True
            continue
        selected = [row["first"], *row["also"]]
        required = []
        for pick in selected:
            repair = pick if isinstance(pick, dict) else None
            key = repair.get("choice") if repair is not None else pick
            if (
                not isinstance(key, str)
                or key not in choices
                or row["state"] == "covered"
                and not can_cover(packet, oid, key)
            ):
                invalid = True
                continue
            uid, anchor = choices[key]
            if uid in withdrawals or uid in required:
                invalid = True
                continue
            ids = candidates[uid]["spans"]
            text = ""
            if repair is not None:
                from .localized_answer import valid_text

                if (
                    set(repair) != {"choice", "text", "anchor", "support"}
                    or not valid_text(repair["text"])
                    or not isinstance(repair["support"], list)
                    or len(repair["support"]) > 7
                ):
                    invalid = True
                    continue
                ids = [repair["anchor"], *repair["support"]]
                allowed = allowed_passages(packet, uid, anchor)
                if not all(isinstance(p, str) and p in allowed for p in ids) or len(
                    set(ids)
                ) != len(ids):
                    invalid = True
                    continue
                if anchor != "scoped":
                    anchor = ids[0]
                    if packet["passages"][anchor]["voice"] == "unestablished":
                        invalid = True
                        continue
                text = repair["text"].strip()
            action = "keep" if repair is None else "replace"
            spans = [] if repair is None else ids
            decision = decisions.setdefault(
                (uid, action, text, tuple(spans)),
                {
                    "id": uid,
                    "action": action,
                    "text": text,
                    "spans": spans,
                    "requirements": [],
                    "basis": [],
                    "choices": [],
                },
            )
            decision["requirements"].append(oid)
            decision["choices"].append(key)
            for p in ids:
                role = "scoped" if anchor == "scoped" else "direct" if p == anchor else "complement"
                decision["basis"].append((oid, p, role))
            required.append(uid)
            usable = True
        if row["state"] == "covered" and len(selected) == len(required):
            complete.append({"id": oid, "units": required})
    if not usable:
        return None
    return list(decisions.values()), complete, withdrawals, not invalid
