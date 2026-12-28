from collections import Counter, defaultdict
import math
from time import perf_counter

from .license import audio_license, safe_public_url
from .models import AudioItem
from .search import active_audio_items
from .search_documents import (
    DOCUMENT_VERSION, EMBEDDING_INPUT_VERSION, content_hash, keyword_matches, normalize_text,
    search_document, terms,
)
from .search_evaluation_inputs import INPUT_VERSION, EvaluationInputError, load_cases, load_vectors


TOP_K = 5
RRF_K = 60
METHODS = ("keyword", "vector", "hybrid")


def catalog_snapshot():
    active = {item.pk: item for item in active_audio_items()}
    known = set(AudioItem.objects.values_list("pk", flat=True))
    return active, known


def _catalog_evidence(item):
    return {
        "title": item.title,
        "creator": item.creator,
        "kind": item.kind,
        "category": item.category,
        "source_code": item.source_id,
        "source": item.source.name,
        "source_url": safe_public_url(item.source_url),
        "license": audio_license(item),
    }


def _eligible(catalog_item, filters):
    return (
        (not filters.get("kind") or catalog_item["kind"] == filters["kind"])
        and (not filters.get("category") or catalog_item["category"] == filters["category"])
        and (not filters.get("license_verified") or catalog_item["license"]["status"] == "verified")
    )


def _order(scores):
    return sorted(scores, key=lambda code: (-scores[code], code))


def _keyword_scores(codes, documents, query):
    query_terms = terms(query)
    scores, evidence = {}, {}
    for code in codes:
        score, matches = keyword_matches(documents[code], query_terms)
        if score:
            scores[code], evidence[code] = score, {"matched_fields": matches}
    return scores, evidence


def _vector_scores(codes, fixture, case_id):
    vector = fixture.queries[case_id]
    scores, reasons = {}, {}
    for code in codes:
        if code in fixture.vectors:
            score = math.fsum(a * b for a, b in zip(vector, fixture.vectors[code], strict=True))
            scores[code] = max(-1.0, min(1.0, score))
            reasons[code] = {"cosine": scores[code], "vector_source": fixture.source}
    return scores, reasons


def _rrf(*rankings):
    scores = defaultdict(float)
    reasons = defaultdict(dict)
    for method, order in rankings:
        for rank, code in enumerate(order, start=1):
            scores[code] += 1 / (RRF_K + rank)
            reasons[code][f"{method}_rank"] = rank
    return scores, reasons


def _result(scores, reasons, evidence, case, allowed_codes, inputs, started, *, reason=None, ran=True):
    order = _order(scores)
    top = order[:TOP_K]
    hit = bool(set(top).intersection(case.expected_codes)) if case.expected_codes and ran else None
    return {
        "status": ("ok" if top else "empty") if ran else "not_run",
        "reason": reason,
        "candidate_count": inputs,
        "ranked_count": len(order),
        "mandatory_violations": sum(code not in allowed_codes for code in order),
        "hit_at_5": hit,
        "first_relevant_rank": next(
            (rank for rank, code in enumerate(order, 1) if code in case.expected_codes), None,
        ),
        "top_5": [
            {"code": code, "score": scores[code], "reason": reasons[code], "catalog": evidence[code]}
            for code in top
        ],
        "elapsed_ms": (perf_counter() - started) * 1000,
    }


def _evaluate_case(case, documents, evidence, fixture):
    started = perf_counter()
    codes = {code for code, item in evidence.items() if _eligible(item, case.filters)}
    empty = "empty_query" if not normalize_text(case.query) else ("no_candidates" if not codes else None)
    counts = {"candidate_count": len(codes)}
    if fixture is not None:
        counts["vector_exclusions"] = {
            reason: sorted(codes.intersection(affected))
            for reason, affected in fixture.excluded_items.items()
        }
        counts["vector_candidate_count"] = len(codes.intersection(fixture.vectors))
    filter_ms = (perf_counter() - started) * 1000

    started = perf_counter()
    keywords, matches = ({}, {}) if empty else _keyword_scores(codes, documents, case.query)
    keyword = _result(
        keywords, matches, evidence, case, codes, len(codes), started,
        reason=empty or ("no_keyword_match" if not keywords else None),
    )

    started = perf_counter()
    vectors, vector_reasons = {}, {}
    vector_reason = empty
    vector_ran = fixture is not None
    if fixture is None:
        vector_reason = "vectors_not_provided"
    elif not empty:
        if case.id not in fixture.queries:
            vector_reason = fixture.excluded_queries.get(case.id, "missing_query_vector")
            vector_ran = False
        else:
            vectors, vector_reasons = _vector_scores(codes, fixture, case.id)
            if not vectors:
                vector_reason = "no_usable_item_vectors"
                vector_ran = fixture.source == "fixture"
    vector = _result(
        vectors, vector_reasons, evidence, case, codes, counts.get("vector_candidate_count", 0),
        started, reason=vector_reason, ran=vector_ran,
    )

    started = perf_counter()
    hybrid_scores, hybrid_reasons = {}, {}
    if fixture is not None:
        hybrid_scores, hybrid_reasons = _rrf(("keyword", _order(keywords)), ("vector", _order(vectors)))
    for code, reason in hybrid_reasons.items():
        if code in matches:
            reason.update(matches[code])
        if code in vector_reasons:
            reason.update(vector_reasons[code])
    hybrid = _result(
        hybrid_scores, hybrid_reasons, evidence, case, codes, len(codes), started,
        reason=vector_reason or ("vector_only_no_keyword_match" if vectors and not keywords else None),
        ran=fixture is not None,
    )
    return {
        "id": case.id,
        "query": case.query,
        "filters": case.filters,
        "expected_codes": case.expected_codes,
        "filter_elapsed_ms": filter_ms,
        **counts,
        "methods": {"keyword": keyword, "vector": vector, "hybrid": hybrid},
    }


def _summary(cases, method, measurement):
    results = [case["methods"][method] for case in cases]
    hits = [result["hit_at_5"] for result in results if result["hit_at_5"] is not None]
    negatives = [
        case["methods"][method] for case in cases
        if not case["expected_codes"] and normalize_text(case["query"])
        and case["methods"][method]["status"] != "not_run"
    ]
    return {
        "measurement": measurement,
        "evaluated_cases": sum(result["status"] != "not_run" for result in results),
        "hit_at_5_cases": len(hits),
        "hits_at_5": sum(hits),
        "hit_at_5": sum(hits) / len(hits) if hits else None,
        "mandatory_violations": sum(result["mandatory_violations"] for result in results),
        "no_relevance_cases": len(negatives),
        "no_relevance_with_results": sum(bool(result["top_5"]) for result in negatives),
        "empty_query_cases": sum(not normalize_text(case["query"]) for case in cases),
        "not_run": dict(Counter(result["reason"] for result in results if result["status"] == "not_run")),
        "elapsed_ms": sum(result["elapsed_ms"] for result in results),
    }


def _comparison(reports, vectors, measurement):
    comparable, excluded = [], {}
    for report in reports:
        vector = report["methods"]["vector"]
        if vector["reason"] in ("empty_query", "no_candidates"):
            comparable.append(report)
            continue
        reasons = []
        if vector["status"] == "not_run":
            reasons.append(vector["reason"])
        if report["candidate_count"] != report["vector_candidate_count"]:
            reasons.append("missing_eligible_item_vectors")
        if reasons:
            excluded[report["id"]] = reasons
        else:
            comparable.append(report)
    return {
        "source": vectors.source,
        "case_ids": [report["id"] for report in comparable],
        "excluded_cases": excluded,
        "excluded_case_count": len(excluded),
        "metrics": {
            method: _summary(comparable, method, "catalog_keyword" if method == "keyword" else measurement)
            for method in METHODS
        },
    }


class EvaluationFileError(EvaluationInputError):
    def __init__(self, input_name, error):
        self.input_name = input_name
        super().__init__(str(error))


def evaluate_catalog_search(cases_data, vectors_data=None, *, vectors_provided=False, generated=False):
    started = perf_counter()
    items, known_codes = catalog_snapshot()
    documents = {code: search_document(item) for code, item in items.items()}
    evidence = {code: _catalog_evidence(item) for code, item in items.items()}
    try:
        cases = load_cases(cases_data, known_codes)
    except EvaluationInputError as error:
        raise EvaluationFileError("cases", error) from error
    fixture = None
    if vectors_provided:
        try:
            fixture = load_vectors(
                vectors_data, cases=cases, documents=documents, known_codes=known_codes, generated=generated,
            )
        except EvaluationInputError as error:
            raise EvaluationFileError("vectors", error) from error
    reports = [_evaluate_case(case, documents, evidence, fixture) for case in cases.values()]
    measurement = f"{fixture.source}_path" if fixture else None
    vector_metrics = None if fixture is None else {
        method: _summary(reports, method, measurement) for method in ("vector", "hybrid")
    }
    missing_query_ids = [] if fixture is None else sorted(
        case.id for case in cases.values()
        if normalize_text(case.query) and case.id not in fixture.queries
    )
    return {
        "data": {
            "cases_version": INPUT_VERSION,
            "document_version": DOCUMENT_VERSION,
            "catalog_sha256": content_hash({
                code: {"document": documents[code].content_hash, "catalog": item}
                for code, item in evidence.items()
            }),
            "active_items": len(items),
            "inactive_items": len(known_codes - items.keys()),
            "vectors": None if fixture is None else {
                "version": INPUT_VERSION,
                "source": fixture.source,
                "model": fixture.model,
                "dimensions": fixture.dimensions,
                "usable_items": len(fixture.vectors),
                "usable_queries": len(fixture.queries),
                "excluded_items": {
                    reason: {"count": len(codes), "codes": codes}
                    for reason, codes in fixture.excluded_items.items()
                },
                "missing_query_ids": missing_query_ids,
                **({
                    "input_version": EMBEDDING_INPUT_VERSION,
                    "generation": fixture.generation,
                    "excluded_queries": {
                        case_id: fixture.excluded_queries.get(case_id, "missing_query_vector")
                        for case_id in missing_query_ids
                    },
                } if generated else {}),
            },
        },
        "top_k": TOP_K,
        "rrf_k": RRF_K,
        "metrics": {
            "catalog_keyword": _summary(reports, "keyword", "catalog_keyword"),
            "fixed_vectors": vector_metrics if not generated else None,
            "generated_vectors": vector_metrics if generated else None,
        },
        "comparison": None if fixture is None else _comparison(reports, fixture, measurement),
        "cases": reports,
        "elapsed_ms": (perf_counter() - started) * 1000,
    }
