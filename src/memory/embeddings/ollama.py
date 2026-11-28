import httpx
from memory.embeddings.base import EmbeddingProvider


def _normalize_model_name(name: str) -> str:
    return name.split(":", 1)[0] if name else ""


def is_model_loaded(model: str, base_url: str, timeout: float = 0.5) -> bool:
    try:
        resp = httpx.get(f"{base_url.rstrip('/')}/api/ps", timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
    except Exception:
        return False

    models = data.get("models") or []
    target = _normalize_model_name(model)
    for entry in models:
        name = _normalize_model_name(entry.get("name") or entry.get("model") or "")
        if name == target:
            return True
    return False


class OllamaEmbedding(EmbeddingProvider):
    def __init__(self, model: str = "nomic-embed-text",
                 base_url: str = "http://localhost:11434"):
        self.model = model
        self.base_url = base_url

    # Embedding models have a fixed context window (nomic-embed-text: 2048 tokens)
    # and Ollama rejects longer input with HTTP 500 instead of truncating. Losing the
    # vector makes the memory invisible to semantic search, and inside `memory reindex`
    # a single raise aborts the whole rebuild, so shrink the prompt and retry instead.
    SHRINK_ATTEMPTS = 8
    SHRINK_FACTOR = 0.8
    SHRINK_FLOOR = 200

    def embed(self, text: str) -> list[float]:
        prompt = text
        for _ in range(self.SHRINK_ATTEMPTS):
            resp = httpx.post(
                f"{self.base_url}/api/embeddings",
                json={"model": self.model, "prompt": prompt},
                timeout=30.0,
            )
            if (
                resp.status_code == 500
                and "context length" in resp.text
                and len(prompt) > self.SHRINK_FLOOR
            ):
                prompt = prompt[: int(len(prompt) * self.SHRINK_FACTOR)]
                continue
            resp.raise_for_status()
            return resp.json()["embedding"]
        raise RuntimeError(
            f"{self.model} rejected the input as too long even after "
            f"{self.SHRINK_ATTEMPTS} shrink attempts"
        )
