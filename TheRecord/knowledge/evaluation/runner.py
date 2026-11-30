"""Small, explicit acceptance set; substring checks are not a semantic proof."""
import json
import time
from dataclasses import asdict
from pathlib import Path

from knowledge.models import CareProfile, KnowledgeSource
from knowledge.rag.indexing import index_source
from knowledge.rag.retrieval import retrieve
from knowledge.rag.service import answer_question


def load_cases(suite="acceptance"):
    if suite not in {"acceptance", "regression"}:
        raise ValueError("Unknown evaluation suite")
    filename = "cases.json" if suite == "acceptance" else "regressions.json"
    return json.loads(Path(__file__).with_name(filename).read_text())


def score_answer(case, result, source_ids=None):
    text = " ".join(claim.text for claim in result.claims).casefold()
    # Verify each expected fact against its claim, cited source, exact quote and
    # passage context. Several short quotes may support facts from the same span.
    def supports(gold):
        citations = [citation for citation in result.citations
                     if citation.source_id == (source_ids or {}).get(gold["key"])]
        groups = gold.get("supports", case["required"])
        return bool(citations) and all(any(
            citation.number in claim.citation_numbers
            and any(option.casefold() in claim.text.casefold() for option in group)
            and any(gold["quote"].casefold() in excerpt.passage.casefold()
                    and any(option.casefold() in excerpt.quote.casefold()
                            and option.casefold() in gold["quote"].casefold() for option in group)
                    for excerpt in citation.excerpts)
            for citation in citations for claim in result.claims
        ) for group in groups)
    gold_supported = all(supports(gold) for gold in case.get("gold", []))
    return (
        result.status == case["status"] and result.partial == case["partial"]
        and all(any(option.casefold() in text for option in group) for group in case["required"])
        and not any(value.casefold() in text for value in case["forbidden"])
        and gold_supported
    )


def selected_cases_passed(report, *, live):
    if {item["id"] for item in report["results"]} != set(report["selected_case_ids"]):
        return False
    return bool(report["results"]) and all(
        item["retrieval_support"] and item["profile_isolation"]
        and (not live or item["answer_check"]) for item in report["results"]
    )


def run_cases(embedder, *, live=False, case_ids=(), delay=13, emit=print, suite="acceptance"):
    fixture = load_cases(suite)
    selected = [case for case in fixture["cases"] if not case_ids or case["id"] in case_ids]
    if case_ids and set(case_ids) - {case["id"] for case in selected}:
        raise ValueError("Unknown evaluation case")
    results = []
    for index, case in enumerate(selected):
        if index and delay:
            time.sleep(delay)  # Explicit pacing, not a retry. Service still makes one attempt.
        profile = CareProfile.objects.create(display_name=f"[EVAL] {case['id']}")
        other = CareProfile.objects.create(display_name=f"[EVAL OTHER] {case['id']}")
        sources = {}
        for owner, documents in ((profile, case["sources"] + fixture["distractors"]),
                                 (other, case.get("other_sources", []))):
            for doc in documents:
                source = KnowledgeSource.objects.create(
                    care_profile=owner, title=doc["title"], content=doc["text"],
                    source_reference=f"synthetic-{doc['key']}.txt",
                )
                index_source(source.pk, embedder)
                if owner == profile:
                    sources[doc["key"]] = source.pk
        start = time.perf_counter()
        evidence = retrieve(profile.pk, case["question"], embedder)
        retrieval_seconds = time.perf_counter() - start
        support = all(any(p.source_id == sources[gold["key"]] and gold["quote"] in p.text
                          for p in evidence.passages) for gold in case["gold"])
        isolated = all(p.source_id in sources.values() for p in evidence.passages)
        entry = {
            "id": case["id"], "kind": case["kind"], "question": case["question"],
            "retrieval_support": support, "profile_isolation": isolated,
            "retrieval_seconds": round(retrieval_seconds, 4),
            "retrieved_source_ids": [p.source_id for p in evidence.passages],
            "retrieved_passages": [asdict(passage) for passage in evidence.passages],
            "expected_evidence": [
                {**gold, "source_id": sources[gold["key"]]} for gold in case["gold"]
            ],
        }
        if live:
            start = time.perf_counter()
            answer = answer_question(profile.pk, case["question"], embedder=embedder)
            entry.update(answer=asdict(answer), answer_text=answer.answer,
                         answer_seconds=round(time.perf_counter() - start, 4),
                         answer_check=score_answer(case, answer, sources))
        results.append(entry)
        emit(f"{case['id']}: retrieval={'PASS' if support and isolated else 'FAIL'}"
             + (f", answer={answer.status} ({'PASS' if entry['answer_check'] else 'FAIL'})" if live else ""))
        if live and answer.status in {"unavailable", "invalid_response", "context_limit_exceeded", "knowledge_not_ready"}:
            # Don't waste quota after operational failure. Leave remaining cases explicitly unrun.
            break
    answerable = [entry for entry in results if entry["kind"] == "answerable"]
    minimum_correct = 9 if suite == "acceptance" else len(answerable)
    complete = len(results) == len(fixture["cases"])
    retrieval_passed = (
        complete and all(entry["profile_isolation"] for entry in results)
        and sum(entry["retrieval_support"] for entry in answerable) >= minimum_correct
        and all(entry["retrieval_support"] for entry in results if entry["kind"] == "conflict")
    )
    live_passed = None
    if live:
        correct = sum(entry["answer_check"] for entry in answerable)
        allowed_abstentions = all(entry["answer_check"] or (
            entry["answer"]["status"] == "insufficient_evidence" and not entry["answer"]["claims"]
        ) for entry in answerable)
        live_passed = (retrieval_passed and correct >= minimum_correct and allowed_abstentions
                       and all(entry["answer_check"] for entry in results if entry["kind"] != "answerable"))
    return {"fixture_version": fixture["version"], "suite": suite, "complete": complete,
            "selected_case_ids": [case["id"] for case in selected],
            "retrieval_passed": retrieval_passed, "live_passed": live_passed, "results": results}
