"""Semantic perception helpers using optional ONNX runtime models."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import List, Optional, Sequence

try:  # pragma: no cover - optional dependency
    import numpy as _np
except Exception:  # pragma: no cover - gracefully handle missing deps
    _np = None  # type: ignore

try:  # pragma: no cover - optional dependency
    import onnxruntime as _ort
except Exception:  # pragma: no cover - degrade to semantic no-op
    _ort = None  # type: ignore


@dataclass
class SemanticMatch:
    """Represents a semantic grounding result."""

    label: str
    confidence: float


class SemanticClient:
    """Optional Tiny VLM client loaded from an ONNX checkpoint."""

    def __init__(
        self,
        model_path: str | None = None,
        *,
        device: str | None = None,
        enabled: bool = True,
        score_threshold: float = 0.25,
    ) -> None:
        self.model_path = model_path
        self.device = device or "cpu"
        self.enabled = enabled and bool(_ort)
        self.score_threshold = score_threshold
        self._session = self._load_session() if self.enabled else None

    def _load_session(self):  # pragma: no cover - model loading exercised in integration
        if not self.model_path:
            return None
        providers: Optional[List[str]] = None
        if self.device.lower() in {"directml", "cuda"}:
            providers = [f"{self.device.upper()}ExecutionProvider", "CPUExecutionProvider"]
        try:
            return _ort.InferenceSession(self.model_path, providers=providers)
        except Exception:
            return None

    @property
    def available(self) -> bool:
        return bool(self._session)

    def match(self, screenshot: object | None, prompts: Sequence[str]) -> List[SemanticMatch]:
        """Return semantic matches ordered by confidence.

        When the ONNX runtime or model is unavailable we return an empty
        list so the rest of the perception stack can continue operating.
        """

        if not self.available or not prompts or screenshot is None:
            return []
        if not _np:  # pragma: no cover - numpy is required for real inference
            return []

        # The reference implementation keeps the feature extraction
        # extremely small.  We resize/crop the screenshot when it is a
        # ``numpy`` array; otherwise, we treat it as unsupported.
        try:
            image = _np.asarray(screenshot)
        except Exception:
            return []

        if image.ndim not in (2, 3):
            return []

        session = self._session
        if not session:
            return []

        # We memoize prompts -> embeddings to avoid recomputation when the
        # caller provides repeated queries.  The ONNX model is expected to
        # expose ``image`` and ``text`` inputs that emit cosine-similarity
        # friendly embeddings.
        image_features = self._run(session, "image", image)
        results: List[SemanticMatch] = []
        for prompt in prompts:
            text_features = self._run(session, "text", prompt)
            if image_features is None or text_features is None:
                continue
            score = float(self._cosine(image_features, text_features))
            if score >= self.score_threshold:
                results.append(SemanticMatch(label=prompt, confidence=score))
        results.sort(key=lambda match: match.confidence, reverse=True)
        return results

    @staticmethod
    @lru_cache(maxsize=128)
    def _encode_text(session, prompt: str):  # pragma: no cover - exercised indirectly
        try:
            output = session.run(None, {"text": [prompt]})
        except Exception:
            return None
        if not output:
            return None
        return output[0][0]

    def _run(self, session, input_type: str, value):  # pragma: no cover - requires model
        if input_type == "image":
            try:
                return session.run(None, {"image": [value]})[0][0]
            except Exception:
                return None
        if input_type == "text":
            return self._encode_text(session, str(value))
        return None

    @staticmethod
    def _cosine(a, b):  # pragma: no cover - simple math helper
        if not _np:
            return 0.0
        a = _np.asarray(a)
        b = _np.asarray(b)
        denom = _np.linalg.norm(a) * _np.linalg.norm(b)
        if denom == 0:
            return 0.0
        return float(_np.dot(a, b) / denom)


__all__ = ["SemanticClient", "SemanticMatch"]

