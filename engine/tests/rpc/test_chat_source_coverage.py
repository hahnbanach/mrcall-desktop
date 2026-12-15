import asyncio
import base64
import json
import time
from datetime import datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest

from tests.rpc.test_company_memory_candidate import (
    MODELS,
    OWNER,
    assert_settled,
    atomic_rewrite,
    calls,
    review_json,
    snapshot,
)
from zylch.auth import clear_session, set_session
from zylch.rpc import firebase_auth
from zylch.services import project_store
from zylch.storage import database
from zylch.storage.models import Blob, Email, EmailBlob
from zylch.storage.storage import Storage
from zylch.tools import ToolFactory
from zylch.tools.contact_tools import SearchLocalMemoryTool
from zylch.tools.local_email_search_tool import SearchLocalEmailsTool
from zylch.tools.read_email_tool import ReadEmailTool


pytest_plugins = ["tests.rpc.test_company_memory_candidate"]


@pytest.fixture
def coverage_case(journey, monkeypatch):
    async def run(scenario, ask, baseline=False):
        from zylch.assistant.source_review import SourceReview
        mixed=scenario in ("mixed_card","mixed_absent","mixed_changed")
        if not scenario.startswith("unopened_") and not mixed:
            monkeypatch.setattr(SourceReview, "requires_compact", lambda self: False)
        owner = OWNER + "@example.test"
        expiry = int(time.time()) + 600
        token = "local-control"

        def verify(value):
            assert value == token
            return {"sub": OWNER, "email": owner, "exp": expiry}

        monkeypatch.setattr(firebase_auth, "verify_firebase_id_token", verify)
        set_session(uid=OWNER, email=owner, id_token=token, expires_at_ms=expiry * 1000)
        monkeypatch.setenv("MEMORY_KEY", "")
        terminal = scenario in {
            "audit_length",
            "audit_empty",
            "audit_twice",
            "audit_deadline",
            "audit_denied",
            "audit_refusal",
        }
        early = terminal or scenario in {"early_conflict", "early_malformed", "early_lookup"}
        model = journey.configure(
            MODELS[1] if terminal or scenario in ("early_conflict","material_scope_retry","material_scope_exhausted","material_scope_partial","material_scope_invalid","material_scope_late") else MODELS[-1]
        )
        if scenario == "audit_deadline":
            monkeypatch.setattr(SourceReview, "final_seconds", 45)
        question = "Which berth did the buoy inspection team assign?"
        statement = "The inspection team assigned berth Q11."
        counter = "The quay register assigns berth P2."
        if early:
            question += " Did the harbourmaster confirm it?"
        project = scenario in {"sufficient", "already_supported"}
        revision = scenario == "revision"
        pending = scenario in {"pending", "direct_pending", "joined_sentence"}
        rediscovery = scenario == "enriched_rediscovery"
        mail_text = "Inspection paint was ordered." if pending else statement
        if mixed:
            mail_text=("Manifest closed. " + "x"*730 + "\n")*123 + statement
        if scenario == "wrapped_original":
            mail_text = "Équipe. " + statement.replace(" assigned", "\r\nassigned")
        project_text = "Safety vests are stored in the forepeak."
        if early:
            project_text = counter
        if project:
            project_text = statement
        elif revision or pending:
            project_text = "Buoy inspection. " + "x" * 8300 + ". " + statement
        if scenario == "joined_sentence":
            split = statement.index("assigned") + 3
            project_text = "é" * (8192-split-2) + ". " + statement
        unopened = scenario.startswith("unopened_")
        narrow = scenario.startswith("unopened_plan_")
        restricted_scope = "Use project files only."
        limited = scenario in ("unopened_plan_restricted", "unopened_plan_malformed")
        if narrow:
            question="Which berth did the inspection team assign, and who assigned it?"
            if limited:
                question+=" "+restricted_scope
            project_text="The file describes an inspection exercise."
        if unopened or mixed:
            if scenario == "unopened_irrelevant":
                mail_text = "The invoice covers replacement screws."
            if scenario == "unopened_covered":
                project_text = statement
            def assess(fields):
                direct = next(({"id": h, "quote": statement} for h,r in fields["originals"].items()
                               if statement in r["text"]), {"id":"","quote":""})
                if narrow:
                    if scenario == "unopened_plan_malformed" and not fields["originals"]:
                        return {"source_scope":{"instruction":"absent source instruction", "allowed":["mail"]}, "requirements":[]}
                    only=limited and not fields["originals"]
                    return {"source_scope":{"instruction":restricted_scope if only else "","allowed":["projects"] if only else ["projects","memory","mail"]},
                            "requirements":[{"phrase":phrase,"target":phrase,"families":["projects"],"need":"practice","direct":direct}
                                            for phrase in ("Which berth did the inspection team assign","who assigned it")]}
                return {"requirements":[{"phrase":question,"target":question,"families":["projects","memory","mail"],
                                         "need":"practice","direct":direct}]}
            model.assess_originals = assess
            model.direct_passages = {"O1":[statement]}
            from zylch.assistant import compact_answer
            def compact(stage, fields):
                if stage == "compact_repair":
                    return ""
                refs = [p for d in fields["documents"] for p,row in d["passages"].items() if row["text"].strip()==statement]
                if narrow and not refs:
                    refs=[p for d in fields["documents"] for p,row in d["passages"].items() if row["text"].strip()==project_text]
                    if stage=="compact_write":
                        return project_text+f" [{refs[0]}]"
                if stage == "compact_write":
                    return statement + f" [{refs[0]}]" if refs else ""
                assert stage=="compact_audit" and refs
                row={**dict.fromkeys(compact_answer.LOCAL, True),"comparison":"not_applicable","independent":True,"needs":["O1"],
                     "derived":False,"calculations":[]}
                if narrow:
                    present=statement in fields["answer"]
                    row["needs"]=["O1","O2"] if present else ["O1"]
                    cov={oid:{"state":"covered" if present else "partial","gap":"" if present else phrase}
                         for oid,phrase in fields["requirements"].items()}
                    return {"language":"en","overall":dict.fromkeys(compact_answer.GLOBAL,True),"units":{"U1":row},"coverage":cov}
                return {"language":"en","overall":dict.fromkeys(compact_answer.GLOBAL,True),
                        "units":{"U1":row},"coverage":{"O1":{"state":"covered","gap":""}}}
            model.compact=compact

        material = scenario in {"material_project","material_recovery","material_absent","material_partial","material_final_window","material_final_gap","material_scope_retry","material_scope_exhausted","material_scope_partial","material_scope_invalid","material_scope_late"}
        if material:
            question = "Which berth does the harbour use, and who assigns it?"
            actual = "The pilot assigns berth Q11 to incoming vessels."
            model.direct_passages = {"O1":[actual], "O2":[actual]}
            adjacent = "The committee discussed modelling the harbour entrance."
            project_text = actual if scenario in ("material_project","material_final_window","material_scope_retry","material_scope_exhausted","material_scope_invalid","material_scope_late") else adjacent
            partial = "Arrivals use berth Q11."
            second = "The duty pilot assigns the berth."
            if scenario in ("material_partial","material_scope_partial"):
                project_text = partial
            mail_text = second if scenario in ("material_partial","material_scope_partial") else actual
            if scenario in ("material_final_window", "material_final_gap", "material_scope_late"):
                observe = SourceReview.observe
                def end_discovery(review, blocks, results):
                    observe(review, blocks, results)
                    if review.has_original():
                        review.started = time.monotonic() - (540 if scenario=="material_scope_late" else 400)
                monkeypatch.setattr(SourceReview,"observe",end_discovery)
            model.requirements = lambda q: {"requirements":[
                {"phrase":"Which berth does the harbour use","target":"The berth actually used for arrivals.","families":["projects","memory","mail"]},
                {"phrase":"who assigns it","target":"The person who makes the allocation.","families":["projects","memory","mail"]},
            ]}
            if scenario in ("material_project","material_recovery","material_absent"):
                def assess_originals(fields):
                    rows = model.requirements(fields["question"])["requirements"]
                    direct = next(({"id":h,"quote":actual} for h,r in fields["originals"].items()
                                   if actual in r["text"]), {"id":"","quote":""})
                    return {"requirements":[{**r,"need":"practice","direct":direct} for r in rows]}
                model.assess_originals = assess_originals
                def adjudicate(fields):
                    result = model.choose(fields)
                    for row in result["decisions"]:
                        row["use"] = [s.replace("/record/unknown","/account/sender") for s in row["use"]]
                    return result
                model.adjudicate = adjudicate
            def coverage(fields, checks):
                responsive = [k for k,c in fields["claims"].items() if c["text"]==actual]
                if scenario in ("material_partial","material_scope_partial"):
                    return [{"id":oid,"state":"answered" if ids else "missing","claims":ids,
                             "reason":"The cited record answers this part." if ids else "The assigning person is unknown."}
                            for oid,answer in [("O1",partial),("O2",second)]
                            for ids in [[k for k,c in fields["claims"].items() if c["text"]==answer]]]
                return [{"id":k,"state":"answered" if responsive else "missing","claims":responsive,
                         "reason":"The original identifies the berth and allocator." if responsive else "The discussion does not establish operational practice."}
                        for k in fields["obligations"]]
            model.coverage = coverage
            if scenario.startswith("material_scope_"):
                if scenario == "material_scope_partial":
                    model.verified_selection = lambda packet: {}
                def choose(fields):
                    calls = [r for r in model.requests if '"sources":' in r["messages"][-1]["content"]]
                    if scenario=="material_scope_invalid":
                        result=model.choose(fields)
                        result["decisions"][-1]["use"]=["P999/record/doc"]
                        return result
                    if scenario in ("material_scope_exhausted","material_scope_late") or scenario=="material_scope_retry" and len(calls)==1 or scenario=="material_scope_partial" and len(calls)>1:
                        return httpx.Response(200,json={"model":model.model,
                            "usage":{"prompt_tokens":140,"completion_tokens":2048,"cost":"0.00002"},
                            "choices":[{"finish_reason":"length","message":{"role":"assistant","content":None}}]})
                    return model.choose(fields)
                model.adjudicate=choose
        with project_store.connection() as (_, space):
            pass
        project_store.create(
            space, "quay", {"notice.txt": base64.b64encode(project_text.encode()).decode()}, owner
        )
        select_project = scenario in {"late_project", "late_unknown", "late_example"}
        late = select_project or scenario == "late_compare"
        former = "The former register lists berth L8."
        target = {"project": "zulu-quay", "path": "minute.txt"}
        if late:
            for n in range(40):
                project_store.write(
                    space,
                    "archive",
                    f"note-{n:03}.txt",
                    base64.b64encode(
                        b"Buoy survey: provisional quay berth for a previous season."
                    ).decode(),
                    0,
                    owner,
                )
            for rev, value in enumerate((former, statement)):
                project_store.write(
                    space,
                    target["project"],
                    target["path"],
                    base64.b64encode(
                        ("Buoy register. " + "x" * 2500 + ". " + value).encode()
                    ).decode(),
                    rev,
                    owner,
                )
        entry_case = scenario in {"entry_history", "entry_competitor"}
        entry_project = "faro-azul"
        entry_current = "La ficha de orientación propone el muelle V7."
        entry_prior = "La primera ficha proponía el muelle W17."
        operative = "La orden firmada sustituye la ficha y asigna el muelle X22."
        if entry_case:
            question = "Welcher Liegeplatz gilt für Faro Azul und was sah die frühere Fassung vor?"
            for version, raw in enumerate(
                (entry_prior, ("Notas del puerto. " * 985) + entry_current)
            ):
                project_store.write(
                    space,
                    entry_project,
                    "status.md",
                    base64.b64encode(raw.encode()).decode(),
                    version,
                    owner,
                )
            for path, raw in [
                ("order.txt", operative + " Faro-azul: Liegeplatz."),
                *((f"notes/{i}.txt", "Unverbindliche frühere Fassung.") for i in range(40)),
            ]:
                source_project = (
                    "capitania"
                    if path == "order.txt" and scenario == "entry_competitor"
                    else entry_project
                )
                project_store.write(
                    space, source_project, path, base64.b64encode(raw.encode()).decode(), 0, owner
                )
        hit = SimpleNamespace(
            blob_id="log",
            namespace="user:company",
            content="Inspectors visited.",
            hybrid_score=1,
            fts_score=1,
            semantic_score=1,
        )
        with database.get_session() as session:
            session.add(
                Blob(id=hit.blob_id, namespace=hit.namespace, owner_id=owner, content=hit.content)
            )
            session.flush()
            session.add(
                Email(
                    id="original",
                    gmail_id="original",
                    thread_id="log",
                    owner_id="peer@example.test" if scenario in ("restricted","material_absent","unopened_plan_acl") else owner,
                    date=datetime(2026, 5, 1),
                    subject="Station filing" if mixed else "Signed assignment" if scenario == "unopened_locators" else "Buoy log" if rediscovery else "Buoy inspection",
                    body_plain=mail_text,
                    from_name="Inspection team" if unopened else "Duty pilot" if material else None,
                )
            )
            session.add(EmailBlob(blob_id=hit.blob_id, email_id="original", owner_id=owner))

        hits = [hit]
        if unopened:
            hits = []
            with database.get_session() as session:
                for n in range(14 if scenario == "unopened_early" else 42):
                    name = f"inspection-{n}"
                    content = ((question + " ") * 10) + (str(n) if n < 8 and scenario == "unopened_late" else "")
                    hits.append(SimpleNamespace(blob_id=name, namespace=hit.namespace, content=content,
                                                hybrid_score=1, fts_score=1, semantic_score=1))
                    session.add(Blob(id=name, namespace=hit.namespace, owner_id=owner, content=content))
                    session.add(Email(id=name, gmail_id=name, thread_id=name, owner_id=owner, subject=("Inspection order invoice " + str(n) if n < 8 and scenario == "unopened_late" else "Inspection order invoice"),
                                      body_plain="Equipment was invoiced.", date=datetime(2026, 6, 1)))
                    session.flush()
                    session.add(EmailBlob(blob_id=name, email_id=name, owner_id=owner))
                hit.content = ("Invoice for replacement mooring screws." if scenario == "unopened_irrelevant"
                               else "Signed assignment from the duty inspector for the receiving wharf.")
                session.query(Blob).filter(Blob.id==hit.blob_id).update({Blob.content:hit.content})
                hits.insert(2 if scenario == "unopened_early" else 19, hit)
            if scenario == "unopened_locators":
                hits = []
            if scenario == "unopened_exhausted":
                original = SourceReview.observe
                def expire(review, blocks, results):
                    original(review,blocks,results)
                    if review.has_original():
                        review.started = time.monotonic() - 400
                monkeypatch.setattr(SourceReview,"observe",expire)
        if scenario == "ranked_original" or rediscovery:
            hits = [
                SimpleNamespace(
                    blob_id=f"unlinked-{n}",
                    namespace="user:company",
                    content="Barrels.",
                    hybrid_score=1,
                    fts_score=1,
                    semantic_score=1,
                )
                for n in range(16)
            ] + hits
            with database.get_session() as session:
                for n in range(32 if rediscovery else 18):
                    session.add(
                        Email(
                            id=f"newer-{n}",
                            gmail_id=f"newer-{n}",
                            thread_id=f"bill-{n}",
                            owner_id=owner,
                            date=datetime(2026, 6, 1) + timedelta(days=n),
                            date_timestamp=2000 + n,
                            subject="Buoy log" if rediscovery else "Buoy invoice",
                            body_plain="Buoy equipment invoice.",
                        )
                    )

            if rediscovery:
                hits = []
            search = SearchLocalEmailsTool(Storage(), owner_id=owner)
            chronological = await search.execute(query="subject:buoy", limit=6)
            ranked = await search.execute(query="subject:buoy", limit=6, rank_for=question)
            assert "original" not in [row["id"] for row in chronological.data["matches"]]
            assert "original" in [row["id"] for row in ranked.data["matches"]]

        if mixed:
            if scenario=="mixed_absent":
                hits=[]
            with database.get_session() as session:
                for n in range(1100):
                    session.add(Email(id=f"recent-{n}",gmail_id=f"recent-{n}",thread_id=f"recent-{n}",owner_id=owner,
                                      subject="Buoy inspection update",body_plain="Equipment checked.",date=datetime(2026,6,1),date_timestamp=2000+n))
            if scenario=="mixed_changed":
                original_get=Storage.get_email_by_supabase_id
                count=0
                def changed(storage,*args,**kwargs):
                    nonlocal count
                    row=original_get(storage,*args,**kwargs)
                    if row and row.get("id")=="original":
                        count+=1
                        if count>1:
                            return {**row,"body_plain":mail_text+"!"}
                    return row
                monkeypatch.setattr(Storage,"get_email_by_supabase_id",changed)
        forbidden_invocations = []
        if limited:
            async def forbidden(tool, *args, **kwargs):
                forbidden_invocations.append(type(tool).__name__)
                raise AssertionError("A restricted tool reached its implementation")

            for tool in (SearchLocalMemoryTool, SearchLocalEmailsTool, ReadEmailTool):
                monkeypatch.setattr(tool, "execute", forbidden)

        async def tools(*args, **kwargs):
            if scenario=="unopened_plan_absent":
                return [],None
            return [
                SearchLocalMemoryTool(
                    SimpleNamespace(search=lambda **kw: hits[: kw["limit"]]), owner_id=owner
                ),
                SearchLocalEmailsTool(Storage(), owner_id=owner),
                ReadEmailTool(Storage(), owner_id=owner),
            ], None

        monkeypatch.setattr(ToolFactory, "create_all_tools", tools)
        before = snapshot()

        options = []

        def dispatch(body):
            if "tools" in body:
                if mixed:
                    return [*calls(["search_company_projects","search_local_emails"],"missing entry","broad"),
                            {"type":"tool_use","id":"history","name":"company_project_history","input":{"project":"quay","path":"missing.md"}}]
                if narrow:
                    if len(model.scripted_requests)==1:
                        if limited:
                            return [*calls(["search_company_projects","search_local_emails","search_local_memory"],"notice.txt"),
                                    {"type":"tool_use","id":"forbidden","name":"read_email","input":{"email_id":"original"}}]
                        return calls(["search_company_projects"],"notice.txt")
                    return [{"type":"tool_use","id":"project","name":"read_company_project","input":{"project":"quay","path":"notice.txt"}}]
                if unopened:
                    if len(model.scripted_requests) == 1:
                        return [*calls(["search_local_memory","search_company_projects"],"inspection"), *calls(["search_local_emails"],"subject:assignment" if scenario == "unopened_locators" else "subject:invoice","mail")]
                    if scenario == "unopened_locators":
                        return "The searches located an inspection record."
                    memory = json.loads(model.results(body)["read-0"])["data"]
                    assert len(memory["previews"]) == 10
                    assert not any("original" in row.get("email_ids", []) for row in memory["previews"])
                    return [{"type":"tool_use","id":"note","name":"read_company_project",
                             "input":{"project":"quay","path":"notice.txt"}}]
                if material:
                    if len(model.scripted_requests) == 1:
                        return calls(["search_company_projects"],"notice.txt")
                    assert len(model.scripted_requests)==2
                    return [{"type":"tool_use","id":"note","name":"read_company_project","input":{"project":"quay","path":"notice.txt"}}]
                if scenario == "entry_history":
                    stage = len(model.scripted_requests)
                    if stage == 1:
                        return calls(["search_company_projects"], entry_project)
                    if stage == 2:
                        result = next(iter(model.results(body).values()))
                        nav = json.loads(result)["data"]
                        first = nav.get("items", nav.get("previews"))[0]
                        assert first["project_role"] == "entry_point" and first["path"] == "status.md"
                        return [{"type": "tool_use", "name": "company_project_history", "id": "history",
                                 "input": {"project": entry_project, "path": "status.md"}}]
                    versions = json.loads(model.results(body)["history"])["data"]["items"]
                    assert [r["revision"] for r in versions] == [2, 1]
                    return [{"type": "tool_use", "name": "read_company_project", "id": "prior",
                             "input": {k: versions[1][k] for k in ("project","path","revision","sha256")}}]
                if scenario == "entry_competitor":
                    return calls(["search_local_emails"], "unrelated")
                if scenario == "late_compare":
                    stage = len(model.scripted_requests)
                    if stage == 1:
                        return [
                            {
                                "type": "tool_use",
                                "id": "search",
                                "name": "search_company_projects",
                                "input": {"query": "buoy", "limit": 1},
                            }
                        ]
                    data = json.loads(model.results(body)["search" if stage == 2 else "history"])[
                        "data"
                    ]["items"]
                    if stage == 2:
                        assert (
                            len(data) == 1
                            and data[0]["project"] == target["project"]
                            and data[0]["revision"] == 2
                        )
                        return [
                            {
                                "type": "tool_use",
                                "id": "history",
                                "name": "company_project_history",
                                "input": target,
                            }
                        ]
                    assert stage == 3 and [r["revision"] for r in data] == [2, 1]
                    return [
                        {
                            "type": "tool_use",
                            "id": f"revision-{r['revision']}",
                            "name": "read_company_project",
                            "input": {**target, "revision": r["revision"], "sha256": r["sha256"]},
                        }
                        for r in data
                    ]
                if early:
                    if len(model.scripted_requests) == 1:
                        return calls(["search_local_emails"], "subject:buoy")
                    assert len(model.scripted_requests) == 2
                    original = {
                        "type": "tool_use",
                        "name": "read_email",
                        "id": "assigned",
                        "input": {"email_id": "original"},
                    }
                    if scenario == "early_lookup":
                        return [original]
                    return [
                        original,
                        {
                            "type": "tool_use",
                            "name": "read_company_project",
                            "id": "register",
                            "input": {"project": "quay", "path": "notice.txt"},
                        },
                        {
                            "type": "tool_use",
                            "name": "read_email",
                            "id": "missing",
                            "input": {"email_id": "unavailable"},
                        },
                    ]
                if rediscovery and len(model.scripted_requests) == 1:
                    return [
                        {
                            "type": "tool_use",
                            "name": "search_local_emails",
                            "id": f"page-{offset}",
                            "input": {"query": "subject:buoy", "offset": offset, "limit": 11},
                        }
                        for offset in (0, 11, 22)
                    ]
                if scenario == "pending" and len(model.scripted_requests) == 1:
                    return calls(["search_company_projects"], "notice.txt")
                if project or pending:
                    if len(model.scripted_requests) == (2 if scenario == "pending" else 1):
                        return [
                            {
                                "type": "tool_use",
                                "name": "read_company_project",
                                "id": "notice",
                                "input": {"project": "quay", "path": "notice.txt"},
                            }
                        ]
                    if scenario == "sufficient":
                        return statement
                tool = (
                    "search_local_emails"
                    if revision or select_project
                    else "search_company_projects"
                )
                return calls(
                    [tool],
                    "notice" if scenario == "ranked_original" else "mooring",
                    str(len(model.scripted_requests)),
                )
            payload = json.loads(body["messages"][-1]["content"])
            if mixed and "alternative_families" in payload:
                return json.dumps({"kind":"retrieve","queries":{"memory":"buoy inspection","mail":"subject:buoy"}})
            if mixed and "candidates" in payload:
                mail=next((c for c in payload["candidates"] if c["family"]=="mail"),None)
                return json.dumps({"open":[mail["id"]] if mail else []})
            if narrow and "alternative_families" in payload:
                assert set(payload["alternative_families"])=={"memory","mail"}
                return json.dumps({"kind":"retrieve","queries":{"memory":"inspection","mail":"subject:invoice"}})
            if narrow and "candidates" in payload:
                options.extend(payload["candidates"])
                chosen=[c["id"] for c in options if "Signed assignment" in c["card_excerpt"]]
                if scenario=="unopened_plan_denied":
                    monkeypatch.setattr(Storage,"get_email_by_supabase_id",lambda *a,**kw: None)
                return json.dumps({"open":chosen[:1]})
            if unopened and "alternative_families" in payload:
                assert payload["alternative_families"] == ["projects"]
                assert payload["empty_project_queries"] == ["inspection"]
                return json.dumps({"kind":"retrieve","queries":{"projects":"mooring assignment"}})
            if unopened and "candidates" in payload:
                assert payload["missing_requirements"] == {"O1":question}
                options.extend(payload["candidates"])
                chosen = [c["id"] for c in options if "Signed assignment" in c["card_excerpt"] or "Signed assignment" in c["title"]]
                assert len(chosen) == (0 if scenario == "unopened_irrelevant" else 1)
                assert scenario == "unopened_locators" or len(options) >= 14
                if scenario == "unopened_denied":
                    monkeypatch.setattr(Storage,"get_email_by_supabase_id",lambda *a,**kw: None)
                return json.dumps({"open":chosen})
            if material:
                if "alternative_families" in payload:
                    assert set(payload["alternative_families"])=={"memory","mail"}
                    return json.dumps({"kind":"retrieve","queries":{"memory":"buoy","mail":"subject:buoy"}})
                if "candidates" in payload:
                    return json.dumps({"open":[c["id"] for c in payload["candidates"] if c["tool"]=="read_email"][:1]})
                if scenario in ("material_partial","material_scope_partial"):
                    for answer in (second,partial):
                        k=next((k for k,r in payload["reads"].items() if r.get("complete") and r.get("text")==answer),None)
                        if k:
                            return review_json([(answer,k,answer)])
                for k,r in payload["reads"].items():
                    if r.get("complete") and r.get("text")==actual:
                        return review_json([(actual,k,actual)])
                k=next(k for k,r in payload["reads"].items() if r.get("text")==adjacent)
                return review_json([(adjacent,k,adjacent)])
            if entry_case:
                if "alternative_families" in payload:
                    return json.dumps({"kind":"retrieve","queries":{"projects":entry_project}})
                if "candidates" in payload:
                    chosen = next(c for c in payload["candidates"] if c["params"].get("path") == "order.txt")
                    old = next(c for c in payload["candidates"] if c["params"].get("path") == "status.md"
                               and c["params"]["revision"] == 1)
                    current = next(c for c in payload["candidates"] if c.get("project_role") == "entry_point")
                    assert current["params"]["revision"] == 2 and "project_role" not in old
                    return json.dumps({"open":[chosen["id"], old["id"]]})
                refs = []
                for quote in [entry_current, operative, entry_prior]:
                    handle = next(k for k, r in payload["reads"].items() if r.get("complete") and quote in r["text"])
                    refs.append((quote, handle, quote))
                return review_json(refs)
            if early:
                if "alternative_families" in payload:
                    assert payload["missing_source"]
                    return '{"kind":"retrieve","queries":{"projects":"notice.txt"}}'
                if "candidates" in payload:
                    selected = next(c for c in payload["candidates"] if c["family"] == "projects")
                    return json.dumps({"open": [selected["id"]]})
                if terminal:
                    assert (
                        body["reasoning"] == {"effort": "low"}
                        and body["response_format"]["type"] == "json_schema"
                    )
                    if scenario == "audit_denied":
                        import os
                        from pathlib import Path

                        settings = Path(os.environ["ZYLCH_PROFILE_DIR"]) / ".env"
                        old = settings.read_text()
                        assert "LLM_DAILY_BUDGET_USD=20" in old
                        atomic_rewrite(settings, old.replace("LLM_DAILY_BUDGET_USD=20", "LLM_DAILY_BUDGET_USD=0"))
                    if len(model.scripted_requests) == 3 or scenario == "audit_twice":
                        reason = (
                            "stop" if scenario in {"audit_empty", "audit_refusal"} else "length"
                        )
                        message = {
                            "role": "assistant",
                            "content": None,
                            "reasoning": "private reasoning must never become an answer",
                        }
                        if scenario == "audit_refusal":
                            message["refusal"] = "policy refusal"
                        return httpx.Response(
                            200,
                            json={
                                "model": model.model,
                                "usage": {
                                    "prompt_tokens": 2665,
                                    "completion_tokens": 3072,
                                    "cost": "0.00002",
                                },
                                "choices": [{"finish_reason": reason, "message": message}],
                            },
                        )
                    assert model.scripted_requests[2]["messages"][-1] == body["messages"][-1]
                    assert model.scripted_requests[2]["messages"][0] != body["messages"][0]
                assert payload["draft"] == ""
                assert all("discovery_only" not in r for r in payload["reads"].values())
                if scenario == "early_malformed":
                    return "unverified model prose"
                mail_id = next(k for k, r in payload["reads"].items() if r.get("text") == statement)
                project_id = next(
                    (k for k, r in payload["reads"].items() if r.get("text") == counter), None
                )
                if not project_id:
                    return review_json(
                        [(statement, mail_id, statement)],
                        ["Did the harbourmaster confirm it"],
                        follow="Find the quay register.",
                    )
                return review_json(
                    [(statement, mail_id, statement), (counter, project_id, counter)],
                    ["Did the harbourmaster confirm it"],
                )

            if "alternative_families" in payload and project:
                return '{"kind":"sufficient"}'
            if "alternative_families" in payload:
                queries = (
                    {"projects": "buoy"}
                    if revision or select_project
                    else {"memory": "buoy", "mail": "subject:buoy"}
                )
                return json.dumps({"kind": "retrieve", "queries": queries})
            if scenario == "late_compare":
                refs = [
                    (
                        v,
                        next(
                            k
                            for k, r in payload["reads"].items()
                            if r.get("complete") and v in r["text"]
                        ),
                        v,
                    )
                    for v in (statement, former)
                ]
                return review_json(refs)
            if "candidates" in payload:
                if select_project:
                    doc = next(
                        c
                        for c in payload["candidates"]
                        if c["params"].get("project") == target["project"]
                    )
                    assert statement in doc["excerpt"]
                    options.append(doc)
                    if scenario == "late_unknown":
                        return json.dumps({"open": [doc["id"], "unknown-candidate"]})
                    if scenario == "late_example":
                        return 'No candidates should be opened. For illustration only: {"open":["C1"]}'
                    if len(options) == 2:
                        return json.dumps({"open": [doc["id"]]})
                    return (
                        "I will open the relevant minute.\n"
                        + json.dumps({"open": [doc["id"]]})
                        + "\nThis contains the decision."
                    )
                if scenario == "ranked_original" or rediscovery:
                    assert "Independently audit the proposed answer" not in str(body["system"])
                    options.extend(payload["candidates"])
                if pending:
                    options.extend(payload["candidates"])
                    return '{"open":["C1"]}'
                return '{"open":["invented-handle"]}'
            for key, row in payload["reads"].items():
                if (
                    scenario == "wrapped_original"
                    and row.get("complete")
                    and row.get("text") == mail_text
                ):
                    return review_json([(statement, key, statement)])
                if row.get("complete") and statement in row.get("text", ""):
                    return review_json([(statement, key, statement)])
            return review_json(gaps=["Which berth"])

        if early:
            model.requirements=lambda q: {"requirements":[
                {"phrase":q.split("?")[0],"target":"The berth assignment.","families":[]},
                {"phrase":"Did the harbourmaster confirm it","target":"The harbourmaster's confirmation.",
                 "families":["projects"] if scenario=="early_lookup" else []}]}
        def localized(packet,request):
            if scenario == "joined_sentence":
                if "units" not in packet:
                    pid = next(p for p, r in packet["passages"].items() if r["text"] == statement)
                    return {"language":"en","units":[{"text":statement,"spans":[pid]}]}
                return {"decisions":[{"id":"U1","action":"keep","text":"","spans":[],"requirements":["O1"]}],"complete":["O1"]}
            if "units" not in packet:
                return model.replay_units(packet,request)
            attempts=sum('"units":' in r["messages"][-1]["content"] for r in model.requests
                         if isinstance(r["messages"][-1]["content"],str))
            if scenario in ("material_scope_exhausted","material_scope_late") or (
                scenario=="material_scope_retry" and attempts==1 or scenario=="material_scope_partial" and attempts>1):
                return httpx.Response(200,json={"model":model.model,"usage":{"prompt_tokens":140,"completion_tokens":2048,"cost":"0.00002"},
                    "choices":[{"finish_reason":"length","message":{"role":"assistant","content":None}}]})
            claims=packet["units"]
            checks=[{"id":k,"decision":"keep"} for k in claims]
            assessed=model.coverage({"obligations":packet["requirements"],"claims":claims},checks)
            decisions=[]
            complete=[]
            for oid in packet["requirements"]:
                row=next(r for r in assessed if r["id"]==oid)
                if early and oid=="O2" or scenario=="material_scope_invalid" and oid=="O2":
                    continue
                if row["state"]=="answered": complete.append(oid)
                for k in row["claims"]:
                    entry=next((v for v in decisions if v["id"]==k),None)
                    if entry: entry["requirements"].append(oid)
                    else: decisions.append({"id":k,"action":"keep","text":"","spans":[],"requirements":[oid]})
            decisions.extend({"id":k,"action":"drop","text":"","spans":[],"requirements":[]}
                             for k in claims if all(d["id"]!=k for d in decisions))
            return {"decisions":decisions,"complete":complete}
        model.localized=localized
        model.replies = [dispatch] * 16
        try:
            result = await ask(question)
            receipt = result["metadata"]["source_review"]
            tools_read = [r["tool"] for r in receipt["reads"]]
            if baseline:
                assert tools_read == ["search_company_projects"] * 10
                assert statement not in result["response"]
            elif mixed:
                stages=receipt["stages"]
                access=next(row for row in stages if row["stage"]=="source_access")
                search=next(row for row in stages if row["stage"]=="source_tools")
                assert access["end_seconds"]<=search["start_seconds"]
                plans=[row for row in stages if row["stage"]=="question_requirements"]
                if plans:
                    assert plans[0]["start_seconds"]>=search["end_seconds"]
                rounds=receipt["coverage"]["rounds"]
                first=next(i for i,group in enumerate(rounds) if any(r["tool"]=="search_local_memory" for r in group))
                assert first<=3 and len(rounds)<=10
                pages=[r for r in receipt["reads"] if r["tool"]=="read_email" and r.get("source_linked")]
                if scenario=="mixed_card":
                    assert len(pages)>1 and sum(r["complete"] for r in pages)==1 and statement in result["response"]
                    import hashlib
                    assert any(ref["source_sha256"]==hashlib.sha256(mail_text.encode()).hexdigest() for claim in receipt["support"] for ref in claim["citations"])
                else:
                    assert not any(r["complete"] for r in pages) and statement not in result["response"]
                    assert bool(pages)==(scenario=="mixed_changed")
            elif scenario == "unopened_plan_malformed":
                assert not forbidden_invocations and not tools_read
                assert "could not verify" in result["response"].lower()
                assert [s["purpose"] for s in receipt["reviews"]] == ["source_access"]
            elif narrow:
                assert not forbidden_invocations
                access = [s for s in receipt["stages"] if s["stage"] == "source_access"]
                assert len(access) == 1 and access[0]["end_seconds"] <= next(s["start_seconds"] for s in receipt["stages"] if s["stage"] == "source_tools")
                opened=[r for r in receipt["reads"] if r["tool"]=="read_email"]
                allowed=scenario in ("unopened_plan_linked","unopened_plan_denied","unopened_plan_acl")
                for name in ("search_local_memory","search_local_emails"):
                    assert tools_read.count(name)==int(allowed)
                if scenario=="unopened_plan_acl":
                    assert all(c["params"].get("email_id")!="original" for c in options)
                    assert not any(r["complete"] and r.get("email_id")=="original" for r in opened)
                elif allowed:
                    assert len(opened)==1 and opened[0]["complete"]==(scenario=="unopened_plan_linked")
                else:
                    assert not opened
                if scenario=="unopened_plan_linked":
                    assert statement in result["response"] and opened[0]["source_linked"]
                    assert any(ref["id"]==opened[0]["id"] for item in receipt["support"] for ref in item["citations"])
                else:
                    assert project_text in result["response"] and statement not in result["response"]
            elif unopened:
                opened = [r for r in receipt["reads"] if r["tool"] == "read_email"]
                expected = scenario in ("unopened_early", "unopened_late", "unopened_locators")
                assert sum(r["purpose"] == "original_selection" for r in receipt["reviews"]) == (
                    0 if scenario in ("unopened_covered","unopened_exhausted") else 1)
                assert [r["complete"] for r in opened] == (
                    [True] if expected else [False] if scenario == "unopened_denied" else [])
                assert (statement in result["response"]) == (expected or scenario == "unopened_covered")
                if expected:
                    if scenario != "unopened_locators":
                        assert receipt["coverage"]["selected_positions"][0] > 3
                        assert opened[0]["source_linked"]
                    assert receipt["support"][0]["citations"][0]["id"] == opened[0]["id"]
            elif material:
                decisions=receipt["coverage_checks"]
                if scenario in ("material_final_window", "material_final_gap"):
                    review_stages = [s for s in receipt["stages"] if s["stage"] in ("localized_generate", "question_requirements", "localized_assess")]
                    assert [s["stage"] for s in review_stages] == ["question_requirements", "localized_generate", "localized_assess"]
                    assert all(400 <= s["start_seconds"] < s["end_seconds"] < 550 and s["stop"]=="end_turn" for s in review_stages)
                    assert not {"read_email","search_local_emails","search_local_memory"}.intersection(tools_read)
                if scenario.startswith("material_scope_"):
                    stages=[r for r in receipt["reviews"] if r["purpose"]=="localized_assess"]
                    if scenario=="material_scope_retry":
                        assert [r["stop"] for r in stages]==["max_tokens","end_turn"]
                        assert stages[0]["visible_chars"]==0 and stages[1]["accepted_units"]==1
                        assert actual in result["response"]
                    elif scenario=="material_scope_partial":
                        assert len(stages)==2 and stages[0]["accepted_units"]==1
                        assert decisions[-1]["revalidated_source_calls"] >= 1
                        assert [r["stop"] for r in stages[1:]]==["max_tokens"]
                        assert partial in result["response"] and second not in result["response"] and "could not verify" in result["response"]
                        assert len(receipt["support"])==1 and receipt["support"][0]["citations"][0]["id"]==next(r["id"] for r in receipt["reads"] if r["tool"]=="read_company_project")
                    elif scenario=="material_scope_late":
                        assert not stages
                        assert not receipt.get("support") and decisions[-1]["decision"]=="discovery_deadline"
                    elif scenario=="material_scope_invalid":
                        assert actual in result["response"] and "could not verify" in result["response"]
                        assert len(stages)==2 and len({s["input_sha256"] for s in stages})==2
                    else:
                        assert len(stages)==3 and len({s["input_sha256"] for s in stages})==2
                        assert not receipt.get("support") and "could not verify" in result["response"]
                else:
                    if scenario=="material_final_gap":
                        assert decisions[-1]["decision"]=="discovery_deadline"
                    elif scenario in ("material_project","material_final_window","material_scope_retry","material_scope_exhausted","material_scope_invalid","material_scope_late"):
                        assert decisions[0]["decision"]=="material_requirements_covered"
                        assert not {"read_email","search_local_emails","search_local_memory"}.intersection(tools_read)
                    else:
                        assert decisions[0]["decision"]==("seek_direct_operating_evidence" if scenario in ("material_recovery","material_absent") else "untried_relevant_sources")
                        if scenario in ("material_partial","material_scope_partial"):
                            assert decisions[0]["obligations"][0]["claims"] and not decisions[0]["obligations"][1]["claims"]
                        else:
                            assert all(not row["claims"] for row in decisions[0]["obligations"])
                        assert tools_read.count("search_local_memory")==tools_read.count("search_local_emails")==1
                    if scenario in ("material_absent", "material_final_gap"):
                        if scenario=="material_absent":
                            assert decisions[-1]["decision"]=="no_untried_relevant_authorized_family"
                        assert not receipt.get("support") and "could not verify" in result["response"]
                    else:
                        if scenario in ("material_partial","material_scope_partial"):
                            assert partial in result["response"] and second in result["response"] and len(receipt["support"])==2
                            assert decisions[-1]["revalidated_source_calls"] >= 2
                        else:
                            assert actual in result["response"] and len(receipt["support"])==1
                        assert all(row["state"]=="answered" and row["claims"] for row in decisions[-1]["obligations"])
                assert adjacent not in result["response"]
            elif entry_case:
                docs = [r for r in receipt["reads"] if r.get("project") in {entry_project, "capitania"}]
                current_pages = [r for r in docs if r["path"] == "status.md" and r["revision"] == 2]
                assert [r["offset"] for r in current_pages] == [0, 8192, 16384]
                assert all(r["requested_revision"] == 2 and r["complete"] for r in current_pages)
                rivals = [r for r in docs if r["path"] == "order.txt" and r["complete"]]
                assert len(rivals) == 1
                assert rivals[0]["project"] == ("capitania" if scenario == "entry_competitor" else entry_project)
                assert entry_current in result["response"] and operative in result["response"]
                assert entry_prior in result["response"]
                assert any(r["path"] == "status.md" and r["revision"] == 1 and r["complete"] for r in docs)
                assert len(receipt["support"]) == 3
            elif early:
                answer_reviews = [r for r in receipt["reviews"] if r["purpose"] == "localized_generate"]
                assert answer_reviews[0]["purpose"] == "localized_generate"
                assert all(
                    r["input_bytes"] < 16000 and (terminal or r["stop"] == "end_turn")
                    for r in receipt["reviews"] if "input_bytes" in r
                )
                if terminal:
                    first = answer_reviews[0]
                    assert (
                        first["effort"] == "low"
                        and first["output_cap"] == 3072
                        and first["visible_chars"] == 0
                    )
                    assert (
                        "reasoning_tokens" not in first and first["usage"]["output_tokens"] == 3072
                    )
                    assert first["stop"] == (
                        "invalid_response"
                        if scenario == "audit_refusal"
                        else "end_turn"
                        if scenario == "audit_empty"
                        else "max_tokens"
                    )
                    assert "private reasoning" not in result["response"]
                if scenario in {"audit_twice", "audit_deadline", "audit_denied", "audit_refusal"}:
                    assert "could not verify" in result[
                        "response"
                    ] and not receipt.get("support")
                elif scenario == "early_malformed":
                    assert "could not verify" in result["response"]
                    assert "unverified model prose" not in result["response"] and not receipt.get(
                        "support"
                    )
                else:
                    assert (
                        statement in result["response"]
                        and counter in result["response"]
                        and "could not verify" in result["response"]
                    )
                    assert len(receipt["support"]) == 2
                if scenario == "early_lookup":
                    assert receipt["coverage"]["trigger"] == "missing_source"
                    assert len(model.scripted_requests) == 6
                elif terminal and scenario not in {
                    "audit_deadline",
                    "audit_denied",
                    "audit_refusal",
                }:
                    assert len(model.scripted_requests) == 4 and len([r for r in receipt["reviews"] if r["purpose"] not in ("source_access", "localized_assess", "question_requirements", "unit_entailment")]) == 2
                    assert answer_reviews[1]["purpose"] == "localized_generate"
                    if scenario != "audit_twice":
                        assert answer_reviews[1]["reasoning_tokens"] == 3
                else:
                    assert len(model.scripted_requests) == (4 if scenario=="early_malformed" else 3)
            elif late:
                pages = [r for r in receipt["reads"] if r["tool"] == "read_company_project"]
                assert pages[0]["project"] == target["project"] and all(
                    r["complete"] for r in pages
                )
                if scenario == "late_compare":
                    assert [r["revision"] for r in pages] == [2, 1]
                    assert receipt["support"][1]["citations"][0]["id"] == pages[1]["id"]
                    assert former in result["response"]
                else:
                    assert receipt["coverage"]["selection"] == (
                        "valid" if scenario == "late_project" else "ranked_fallback"
                    )
                    assert receipt["coverage"]["opened"][0] == options[0]["id"]
                    assert len(receipt["coverage"]["opened"]) == (
                        1 if scenario == "late_project" else 3
                    )
                    confirmations = [r for r in receipt["reviews"] if r["purpose"] == "original_selection_confirmation"]
                    assert len(confirmations) == (0 if scenario == "late_unknown" else 1)
                    assert pages[0]["revision"] == 2
                assert statement in result["response"]
            elif project:
                assert tools_read == ["read_company_project"]
                assert len(model.scripted_requests) == 2
                assert statement in result["response"].replace("\r\n", " "), result
            elif pending:
                pages = [r for r in receipt["reads"] if r["tool"] == "read_company_project"]
                assert [p["offset"] for p in pages] == [0, 8192]
                assert pages[1]["requested_revision"] == pages[0]["revision"] == 1
                selected = next(c for c in options if c["id"] == "C1")
                assert (
                    selected["params"]["sha256"]
                    == project_store.read("quay", "notice.txt", 1)["sha256"]
                )
                assert selected["params"]["offset"] == 8192
                assert any(c["tool"] == "read_email" and c["id"] != "C1" for c in options)
                assert not any(r["tool"] == "read_email" for r in receipt["reads"])
                assert receipt["coverage"]["opened"] == ["C1"]
                assert receipt["coverage"]["selected"] == ["memory", "mail"]
                if scenario == "joined_sentence":
                    assert [r["id"] for r in receipt["support"][0]["citations"]] == [p["id"] for p in pages]
                    assert [(c["start"]+c["offset"], c["end"]+c["offset"], c["source_sha256"])
                            for c in receipt["support"][0]["citations"]] == [
                                (8192-split, 8192, selected["params"]["sha256"]),
                                (8192, 8192+len(statement)-split, selected["params"]["sha256"])]
                    assert receipt["scope_decisions"][-1]["units"][0]["spans"] == [
                        [pages[0]["id"], 8192-split, 8192], [pages[1]["id"], 0, len(statement)-split]]
                else:
                    assert receipt["support"][0]["citations"][0]["id"] == pages[1]["id"]
                assert statement in result["response"].replace("\r\n", " ")
            elif rediscovery:
                original = next(c for c in options if c["params"].get("email_id") == "original")
                assert original["id"] == "C33" and original["from_read"] == "R3"
                assert original["excerpt_from"] != original["from_read"]
                assert statement in original["excerpt"]
                assert options[0] == original
                assert len([c for c in options if c["family"] == "mail"]) == 32
                assert original["id"] in receipt["coverage"]["opened"]
                assert statement in result["response"].replace("\r\n", " ")
            elif revision:
                coverage = receipt["coverage"]
                assert coverage["family"] == "mail" and coverage["selected"] == ["projects"]
                pages = [r for r in receipt["reads"] if r["tool"] == "read_company_project"]
                assert [p["offset"] for p in pages] == [0, 8192]
                assert all(p["complete"] and p["requested_revision"] == 1 for p in pages)
                assert statement in result["response"].replace("\r\n", " ")
                assert len(coverage["rounds"]) <= 10
            else:
                coverage = receipt["coverage"]
                assert set(coverage["selected"]) == {"memory", "mail"}
                assert len(coverage["rounds"]) <= 10
                assert tools_read.count("search_company_projects") == (
                    3 if scenario == "ranked_original" else 2
                )
                if scenario != "ranked_original":
                    assert [r[0]["outcome"] for r in coverage["rounds"][:2]] == ["empty", "empty"]
                assert "search_local_memory" in tools_read and "search_local_emails" in tools_read
                if scenario == "restricted":
                    assert "read_email" not in tools_read and statement not in result["response"]
                    assert "Which berth" in result["response"]
                else:
                    if scenario == "ranked_original":
                        linked = next(
                            c for c in options if c["params"].get("email_id") == "original"
                        )
                        assert linked["card_rank"] == 17 and linked["family"] == "memory"
                        assert statement in linked["excerpt"] and linked["card_excerpt"]
                        assert sum(c["params"].get("email_id") == "original" for c in options) == 1
                        assert any(c["family"] == "projects" for c in options)
                        assert linked["id"] in coverage["opened"]
                        assert coverage["selection"] == "ranked_fallback"
                        assert statement in result["response"].replace("\r\n", " ")
                        assert any(r.get("source_linked") for r in receipt["reads"])
                    else:
                        assert tools_read[-1] == "read_email" and statement in result["response"].replace("\r\n", " ")
                    if scenario == "wrapped_original":
                        import hashlib

                        citation = receipt["support"][0]["citations"][0]
                        raw = mail_text[citation["start"] : citation["end"]]
                        assert (
                            citation["match"] == "exact" and citation["email_id"] == "original"
                        )
                        assert (
                            citation["source_sha256"]
                            == hashlib.sha256(mail_text.encode()).hexdigest()
                        )
                        assert (
                            citation["quote_sha256"]
                            == citation["span_sha256"]
                            == hashlib.sha256(raw.encode()).hexdigest()
                        )
                        assert raw.replace("\r\n", " ") == statement
                    linked_read = next(r for r in receipt["reads"] if r.get("source_linked"))
                    assert receipt["support"][0]["citations"][0]["id"] == linked_read["id"]
            assert snapshot() == before
            assert_settled(model)
            return {
                "scenario": scenario,
                "provider_calls": len(model.requests),
                "review": receipt,
                "response": result["response"],
                "protected_store_unchanged": True,
                "external_spend": 0,
            }
        finally:
            clear_session()

    return run


@pytest.mark.parametrize(
    "scenario",
    [
        "linked",
        "restricted",
        "sufficient",
        "revision",
        "already_supported",
        "pending",
        "direct_pending",
        "joined_sentence",
        "unopened_early", "unopened_late", "unopened_denied", "unopened_exhausted",
        "unopened_irrelevant", "unopened_covered", "unopened_locators",
        "unopened_plan_linked","unopened_plan_restricted","unopened_plan_malformed","unopened_plan_absent","unopened_plan_denied","unopened_plan_acl",
        "mixed_card","mixed_absent","mixed_changed","ranked_original",
        "wrapped_original",
        "late_project",
        "late_unknown",
        "late_example",
        "late_compare",
        "entry_history",
        "entry_competitor",
        "material_project",
        "material_recovery",
        "material_partial",
        "material_final_window",
        "material_final_gap",
        "material_scope_retry",
        "material_scope_exhausted",
        "material_scope_partial",
        "material_scope_invalid",
        "material_scope_late",
        "material_absent",
        "enriched_rediscovery",
        "early_conflict",
        "early_malformed",
        "early_lookup",
        "audit_length",
        "audit_empty",
        "audit_twice",
        "audit_deadline",
        "audit_denied",
        "audit_refusal",
    ],
)
def test_scoped_retrieval_after_repeated_discovery(coverage_case, journey, scenario):
    asyncio.run(coverage_case(scenario, journey.ask))


def test_followup_memory_page_keeps_its_original_link_scope():
    from zylch.assistant.source_coverage import SourceCoverage

    coverage = SourceCoverage()
    coverage.track(
        "search_local_memory",
        {"messages": [{"email_id": "harbour-note"}], "next_after_email_id": None},
        "R2",
        {"source_blob_id": "mooring", "after_email_id": "first-note"},
    )
    assert coverage.candidates[0]["params"] == {
        "source_blob_id": "mooring",
        "email_id": "harbour-note",
    }


def test_one_original_handle_preserves_separate_link_provenance_and_project_versions():
    from zylch.assistant.source_coverage import SourceCoverage

    coverage = SourceCoverage()
    coverage.track("search_local_emails", {"matches": [{"id": "C3"}]}, "R1", {})
    for handle, blob in (("R2", "west"), ("R3", "east")):
        card = {
            "blob_id": blob,
            "card_excerpt": blob,
            "email_sources": {"messages": [{"email_id": "C3"}]},
        }
        coverage.track("search_local_memory", {"results": [card]}, handle, {})
    assert [c["id"] for c in coverage.candidates] == ["C1", "C1", "C1"]
    for c in coverage.candidates[1:]:
        assert c["card_excerpt"] == c["params"]["source_blob_id"]
        assert c["card_from"] == c["from_read"]
    for rev in (1, 2):
        doc = {
            "project": "buoys",
            "path": "log",
            "revision": rev,
            "sha256": str(rev),
            "excerpt": f"version {rev}",
        }
        coverage.track("search_company_projects", {"items": [doc]}, f"R{3 + rev}", {})
    a, b = coverage.candidates[-2:]
    assert a["id"] != b["id"] and a["excerpt"] == "version 1" and b["excerpt"] == "version 2"


def test_expired_discovery_cannot_dispatch_or_consume_the_finalization_window():
    from zylch.assistant.source_review import SourceDeadline, SourceReview

    async def run():
        review = SourceReview("Which berth?")
        review.started -= review.discovery_seconds + 1

        async def final():
            return "final stage"

        with pytest.raises(SourceDeadline):
            await review.dispatch(lambda: pytest.fail("unexpected admission"), "discovery")
        assert await review.dispatch(final, "answer", final=True) == "final stage"
        review.started -= review.final_seconds
        with pytest.raises(SourceDeadline):
            await review.dispatch(
                lambda: pytest.fail("unexpected late admission"), "answer", final=True
            )

    asyncio.run(run())


def test_slow_provider_stops_at_internal_deadline_without_another_dispatch():
    from zylch.assistant.source_review import SourceDeadline, SourceReview

    async def run():
        review = SourceReview("Which berth?")
        review.discovery_seconds = 0.02
        with pytest.raises(SourceDeadline):
            await review.dispatch(lambda: asyncio.sleep(10), "discovery", input_bytes=500)
        (stage,) = review.stages
        assert stage["stop"] == "internal_deadline"
        assert stage["settlement"] == "unknown_until_native_ledger_receipt"
        assert stage["input_bytes"] == 500 and stage["end_seconds"] < 1

    asyncio.run(run())


@pytest.mark.parametrize(
    ("response", "selection"),
    [
        ('{"open":["C1"]}', ["C1"]),
        ('I selected C2.\n```json\n{"open":["C2"]}\n```', None),
        ('Considering the source [C1], I selected {"open":["C1"]}.', None),
        ('{"open":["C1"]} but {"open":["C2"]}', None),
        ('First C2. Final {"open":["C1"]}', None),
        ('{"other":{"open":["C1"]}}', None),
        ('{"open":["C1"],"open":["C2"]}', None),
        ('[{"open":["C1"]}]', None),
        ('No candidates should be opened. For illustration only: {"open":["C1"]}', None),
        ("C1 seems plausible", None),
    ],
)
def test_bounded_structured_project_selection(response, selection):
    from zylch.assistant.source_coverage import selected_handles

    assert selected_handles(response) == selection


def test_completed_original_selection_is_not_repeated_for_the_same_disclosure():
    from zylch.assistant.source_review import SourceReview

    review = SourceReview("Which signal does the night watch use?", session=None)
    coverage = review.coverage
    selected_packets = []

    async def abstain(review, fields, instruction, clock, purpose):
        selected_packets.append(fields)
        return '{"open":[]}'

    agent = SimpleNamespace(tool_map={"read_email": object()}, _review_json=abstain)
    coverage.track("search_local_emails", {"matches":[{"id":"dispatch","subject":"Signal trial"}]},
                   "R1", {"query":"signal"})
    missing = {"O1":"The signal in service."}
    asyncio.run(coverage.select_originals(agent, review, None, None, "control", ["mail"], {}, missing))
    asyncio.run(coverage.select_originals(agent, review, None, None, "control", ["mail"], {}))
    assert len(selected_packets) == 1
    assert coverage.decision["selection"] == "no_selection" and not coverage.decision["opened"]
