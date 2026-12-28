from hashlib import sha256
from time import perf_counter
from types import SimpleNamespace

from .search_documents import (
    DOCUMENT_VERSION, EMBEDDING_INPUT_VERSION, embedding_document_input, embedding_input_hash,
    normalize_text,
)
from .search_evaluation_inputs import (
    EMBEDDING_DIMENSIONS, EMBEDDING_MODEL, INPUT_VERSION, EvaluationInputError, unit_vector,
)


BATCH_SIZE = 16


class EmbeddingError(ValueError):
    pass


class MockEmbeddings:
    def create(self, *, model, input, encoding_format):
        rows = []
        for index, value in reversed(list(enumerate(input))):
            # Stable synthetic values exercise the response contract without measuring search quality.
            digest = sha256(value.encode("utf-8")).digest()
            vector = [(byte - 127.5) / 128 for byte in digest] * (EMBEDDING_DIMENSIONS // len(digest))
            rows.append(SimpleNamespace(index=index, embedding=vector))
        return SimpleNamespace(
            model=model, data=rows, usage=SimpleNamespace(prompt_tokens=0, total_tokens=0),
        )


def _embed(client, inputs):
    try:
        response = client.embeddings.create(
            model=EMBEDDING_MODEL, input=inputs, encoding_format="float",
        )
    except TimeoutError as error:
        raise EmbeddingError("embedding request timed out") from error
    except EmbeddingError:
        raise
    except Exception as error:
        raise EmbeddingError("embedding request failed") from error

    try:
        if response.model != EMBEDDING_MODEL:
            raise EmbeddingError("embedding response model mismatch")
        if len(response.data) != len(inputs):
            raise EmbeddingError("embedding response count mismatch")
        vectors = {}
        for row in response.data:
            index = row.index
            if type(index) is not int or not 0 <= index < len(inputs) or index in vectors:
                raise EmbeddingError("embedding response has an invalid or duplicate index")
            unit_vector(row.embedding, f"response[{index}]", EMBEDDING_DIMENSIONS)
            vectors[index] = row.embedding
        usage = (response.usage.prompt_tokens, response.usage.total_tokens)
        if any(type(count) is not int or count < 0 for count in usage) or usage[1] < usage[0]:
            raise EmbeddingError("embedding response has invalid token usage")
        return [vectors[index] for index in range(len(inputs))], usage
    except EvaluationInputError as error:
        raise EmbeddingError(f"invalid embedding response: {error}") from error
    except (AttributeError, TypeError) as error:
        raise EmbeddingError("invalid embedding response structure") from error


def generate_embeddings(documents, cases, client, *, source):
    started = perf_counter()
    item_inputs = []
    for code, document in sorted(documents.items()):
        value = embedding_document_input(document)
        if value:
            item_inputs.append((value, {
                "code": code, "document_version": DOCUMENT_VERSION, "content_hash": document.content_hash,
            }))
    query_inputs = []
    for case_id, case in sorted(cases.items()):
        value = normalize_text(case.query)
        if value:
            query_inputs.append((value, {"case_id": case_id}))

    inputs = item_inputs + query_inputs
    requests = prompt_tokens = total_tokens = 0
    for offset in range(0, len(inputs), BATCH_SIZE):
        batch = inputs[offset:offset + BATCH_SIZE]
        vectors, usage = _embed(client, [value for value, _ in batch])
        requests += 1
        prompt_tokens += usage[0]
        total_tokens += usage[1]
        for (value, record), vector in zip(batch, vectors, strict=True):
            record.update(model=EMBEDDING_MODEL, input_hash=embedding_input_hash(value), vector=vector)

    return {
        "version": INPUT_VERSION,
        "source": source,
        "model": EMBEDDING_MODEL,
        "dimensions": EMBEDDING_DIMENSIONS,
        "input_version": EMBEDDING_INPUT_VERSION,
        "items": [record for _, record in item_inputs],
        "queries": [record for _, record in query_inputs],
        "generation": {
            "sent_items": len(item_inputs),
            "sent_queries": len(query_inputs),
            "requests": requests,
            "api_requests": requests if source == "openai" else 0,
            "prompt_tokens": prompt_tokens,
            "total_tokens": total_tokens,
            "elapsed_ms": (perf_counter() - started) * 1000,
        },
    }
