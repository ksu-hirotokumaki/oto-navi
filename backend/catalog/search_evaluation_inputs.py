from collections import defaultdict
from dataclasses import dataclass
import math
import re

from django.core.exceptions import ValidationError

from .models import AudioCategory, AudioItem
from .search import validate_search_combination
from .search_documents import (
    DOCUMENT_VERSION, EMBEDDING_INPUT_VERSION, embedding_document_input, embedding_input_hash,
    normalize_text,
)


INPUT_VERSION = 1
EMBEDDING_MODEL = "text-embedding-3-small"
EMBEDDING_DIMENSIONS = 1536
EMBEDDING_SOURCES = ("mock", "openai")
GENERATION_COUNTS = (
    "sent_items", "sent_queries", "requests", "api_requests", "prompt_tokens", "total_tokens",
)
SHA256 = re.compile(r"[0-9a-f]{64}")


class EvaluationInputError(ValueError):
    pass


def _require(condition, path, reason):
    if not condition:
        raise EvaluationInputError(f"{path}: {reason}")


def _object(value, path, fields, *, optional=()):
    _require(type(value) is dict, path, "expected an object")
    _require(
        set(fields) <= value.keys() <= set(fields) | set(optional),
        path, "missing or unknown fields",
    )
    return value


def _array(value, path):
    _require(type(value) is list, path, "expected an array")
    return value


def _text(value, path, *, blank=False):
    _require(type(value) is str and (blank or bool(value.strip())), path, "expected a string")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as error:
        raise EvaluationInputError(f"{path}: invalid Unicode string") from error
    return value


def _positive_int(value, path):
    _require(type(value) is int and value > 0, path, "expected a positive integer")
    return value


def _version(value):
    _require(_positive_int(value, "version") == INPUT_VERSION, "version", "unsupported input version")


@dataclass(frozen=True)
class EvaluationCase:
    id: str
    query: str
    filters: dict
    expected_codes: tuple


def load_cases(data, known_codes):
    _object(data, "$", {"version", "cases"})
    _version(data["version"])
    cases = {}
    for index, row in enumerate(_array(data["cases"], "cases")):
        path = f"cases[{index}]"
        _object(row, path, {"id", "query", "filters", "expected_codes"})
        case_id = _text(row["id"], f"{path}.id")
        _require(case_id not in cases, f"{path}.id", "duplicate case ID")
        query = _text(row["query"], f"{path}.query", blank=True)
        filters = _object(row["filters"], f"{path}.filters", set(), optional={
            "kind", "category", "license_verified",
        })
        kind, category = filters.get("kind", ""), filters.get("category", "")
        _require(kind == "" or kind in AudioItem.Kind.values, f"{path}.filters.kind", "unknown kind")
        _require(
            category == "" or category in AudioCategory.values,
            f"{path}.filters.category", "unknown category",
        )
        try:
            validate_search_combination(kind, category)
        except ValidationError as error:
            raise EvaluationInputError(f"{path}.filters.category: incompatible kind") from error
        _require(
            type(filters.get("license_verified", False)) is bool,
            f"{path}.filters.license_verified", "expected a boolean",
        )
        expected = _array(row["expected_codes"], f"{path}.expected_codes")
        for offset, code in enumerate(expected):
            code_path = f"{path}.expected_codes[{offset}]"
            _text(code, code_path)
            _require(code in known_codes, code_path, f"unknown item code {code!r}")
        _require(len(expected) == len(set(expected)), f"{path}.expected_codes", "duplicate expected code")
        cases[case_id] = EvaluationCase(case_id, query, filters, tuple(expected))
    _require(bool(cases), "cases", "at least one case is required")
    return cases


def unit_vector(raw, path, dimensions):
    values = _array(raw, path)
    _require(bool(values), path, "empty vector")
    _require(len(values) == dimensions, path, f"dimension mismatch (expected {dimensions})")
    numbers = []
    for index, value in enumerate(values):
        entry = f"{path}[{index}]"
        _require(type(value) in (int, float), entry, "expected a number")
        try:
            number = float(value)
        except OverflowError as error:
            raise EvaluationInputError(f"{entry}: non-finite value") from error
        _require(math.isfinite(number), entry, "non-finite value")
        numbers.append(number)
    scale = max(map(abs, numbers))
    _require(scale > 0, path, "zero-norm vector")
    scaled = [number / scale for number in numbers]
    norm = math.hypot(*scaled)
    return tuple(number / norm for number in scaled)


@dataclass(frozen=True)
class EvaluationVectors:
    source: str
    model: str
    dimensions: int
    vectors: dict
    queries: dict
    excluded_items: dict
    excluded_queries: dict
    generation: dict | None


def load_vectors(data, *, cases, documents, known_codes, generated=False):
    fields = {"version", "source", "model", "dimensions", "items", "queries"}
    if generated:
        fields |= {"input_version", "generation"}
    _object(data, "$", fields)
    _version(data["version"])
    source = data["source"]
    _require(source in (EMBEDDING_SOURCES if generated else ("fixture",)), "source", "unexpected vector source")
    model = _text(data["model"], "model")
    dimensions = _positive_int(data["dimensions"], "dimensions")
    generation = None
    if generated:
        _require(model == EMBEDDING_MODEL, "model", "unexpected embedding model")
        _require(dimensions == EMBEDDING_DIMENSIONS, "dimensions", "unexpected embedding dimensions")
        _require(_positive_int(data["input_version"], "input_version") == EMBEDDING_INPUT_VERSION,
                 "input_version", "unsupported serialized input version")
        generation = _object(data["generation"], "generation", {*GENERATION_COUNTS, "elapsed_ms"})
        for field in GENERATION_COUNTS:
            value = generation[field]
            _require(type(value) is int and value >= 0, f"generation.{field}", "expected a nonnegative integer")
        elapsed = generation["elapsed_ms"]
        _require(type(elapsed) in (int, float) and 0 <= elapsed < math.inf,
                 "generation.elapsed_ms", "expected a finite nonnegative number")
    vectors, queries = {}, {}
    excluded = defaultdict(list)
    seen = set()
    query_exclusions = {}

    for index, row in enumerate(_array(data["items"], "items")):
        path = f"items[{index}]"
        _object(row, path, {"code", "model", "document_version", "content_hash", "vector"}
                | ({"input_hash"} if generated else set()))
        code = _text(row["code"], f"{path}.code")
        _require(code in known_codes, f"{path}.code", f"unknown item code {code!r}")
        _require(code not in seen, f"{path}.code", f"duplicate item code {code!r}")
        seen.add(code)
        _require(row["model"] == model, f"{path}.model", "model mismatch")
        version = _positive_int(row["document_version"], f"{path}.document_version")
        digest = _text(row["content_hash"], f"{path}.content_hash")
        _require(bool(SHA256.fullmatch(digest)), f"{path}.content_hash", "expected SHA-256")
        if generated:
            _require(type(row["input_hash"]) is str and bool(SHA256.fullmatch(row["input_hash"])),
                     f"{path}.input_hash", "expected SHA-256")
        unit = unit_vector(row["vector"], f"{path}.vector", dimensions)
        if code not in documents:
            excluded["inactive"].append(code)
        elif version != DOCUMENT_VERSION:
            excluded["stale_document_version"].append(code)
        elif digest != documents[code].content_hash:
            excluded["stale_content_hash"].append(code)
        elif generated and row["input_hash"] != embedding_input_hash(embedding_document_input(documents[code])):
            excluded["stale_input_hash"].append(code)
        else:
            vectors[code] = unit

    excluded["missing"] = sorted(documents.keys() - seen)
    seen_queries = set()
    for index, row in enumerate(_array(data["queries"], "queries")):
        path = f"queries[{index}]"
        _object(row, path, {"case_id", "model", "vector", "input_hash" if generated else "query"})
        case_id = _text(row["case_id"], f"{path}.case_id")
        _require(case_id in cases, f"{path}.case_id", f"unknown case ID {case_id!r}")
        _require(case_id not in seen_queries, f"{path}.case_id", f"duplicate case ID {case_id!r}")
        seen_queries.add(case_id)
        _require(row["model"] == model, f"{path}.model", "model mismatch")
        query = normalize_text(cases[case_id].query)
        unit = unit_vector(row["vector"], f"{path}.vector", dimensions)
        if generated:
            digest = row["input_hash"]
            _require(type(digest) is str and bool(SHA256.fullmatch(digest)), f"{path}.input_hash", "expected SHA-256")
            if not query or digest != embedding_input_hash(query):
                query_exclusions[case_id] = "empty_query" if not query else "stale_query_input_hash"
                continue
        else:
            fixture_query = _text(row["query"], f"{path}.query", blank=True)
            _require(normalize_text(fixture_query) == query, f"{path}.query", "case query mismatch")
        queries[case_id] = unit

    reasons = ("missing", "stale_document_version", "stale_content_hash", "inactive")
    if generated:
        reasons += ("stale_input_hash",)
    return EvaluationVectors(source, model, dimensions, vectors, queries, {
        reason: sorted(excluded[reason]) for reason in reasons
    }, query_exclusions, generation)
