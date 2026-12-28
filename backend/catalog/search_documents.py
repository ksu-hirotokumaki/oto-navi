from dataclasses import dataclass
from hashlib import sha256
import json
import re
import unicodedata


DOCUMENT_VERSION = 1
EMBEDDING_INPUT_VERSION = 1
FIELD_WEIGHTS = {"title": 4, "category": 2, "tags": 3, "description": 1}
WORDS = re.compile(r"[a-z0-9]+|[ァ-ヺー]+|[\u3400-\u9fff々]+|[ぁ-ゖ]+")


def normalize_text(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def terms(text):
    return {
        word for word in WORDS.findall(normalize_text(text))
        if word.isascii() or len(word) >= 2
    }


def content_hash(value):
    serialized = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return embedding_input_hash(serialized)


def embedding_input_hash(text):
    return sha256(text.encode("utf-8")).hexdigest()


def embedding_document_input(document):
    fields = {**document.fields, "tags": [tag for tag in document.fields["tags"] if tag]}
    if not any(fields.values()):
        return ""
    return json.dumps(fields, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


@dataclass(frozen=True)
class SearchDocument:
    fields: dict
    content_hash: str


def search_document(item):
    # These are the recorded catalog fields, with category expanded to its label.
    tags = item.tags if isinstance(item.tags, list) else []
    fields = {
        "title": normalize_text(item.title),
        "category": normalize_text(item.get_category_display()),
        "tags": [normalize_text(tag) for tag in tags if isinstance(tag, str)],
        "description": normalize_text(item.description),
    }
    return SearchDocument(fields, content_hash({"version": DOCUMENT_VERSION, "fields": fields}))


def keyword_matches(document, query_terms):
    score = 0
    evidence = []
    for field, weight in FIELD_WEIGHTS.items():
        values = document.fields[field]
        if field != "tags":
            values = [values]
        field_matches = set()
        for value in values:
            matches = sorted(query_terms & terms(value))
            if matches:
                field_matches.update(matches)
                evidence.append({"field": field, "text": value, "terms": matches})
        score += weight * len(field_matches)
    return score, evidence
