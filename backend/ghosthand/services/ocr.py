"""OCR integration helpers."""
from __future__ import annotations

import importlib
import importlib.util
from dataclasses import dataclass
from typing import Iterable, List, Optional, Sequence, Tuple


@dataclass
class OCRSpan:
    text: str
    confidence: float
    bounds: Tuple[int, int, int, int]


class _BaseOCR:
    def recognize(self, image, languages: Sequence[str]) -> List[OCRSpan]:  # pragma: no cover - abstract
        raise NotImplementedError


class _TesseractOCR(_BaseOCR):
    def __init__(self) -> None:
        self._pytesseract = importlib.import_module("pytesseract")

    def recognize(self, image, languages: Sequence[str]) -> List[OCRSpan]:
        config = "--oem 1 --psm 6"
        lang = "+".join(languages) if languages else "eng"
        data = self._pytesseract.image_to_data(
            image,
            lang=lang,
            config=config,
            output_type=self._pytesseract.Output.DICT,
        )
        spans: List[OCRSpan] = []
        for i, text in enumerate(data["text"]):
            if not text.strip():
                continue
            confidence = float(data["conf"][i]) / 100.0 if data["conf"][i] != "-1" else 0.0
            x, y, w, h = data["left"][i], data["top"][i], data["width"][i], data["height"][i]
            spans.append(OCRSpan(text=text.strip(), confidence=confidence, bounds=(x, y, x + w, y + h)))
        return spans


class _MemoryOCR(_BaseOCR):
    def recognize(self, image, languages: Sequence[str]) -> List[OCRSpan]:
        return []


class OCRClient:
    def __init__(self, backend: Optional[str] = None) -> None:
        self._backend = self._resolve_backend(backend)

    def _resolve_backend(self, backend: Optional[str]) -> _BaseOCR:
        if backend == "pytesseract":
            return _TesseractOCR()
        if backend == "memory":
            return _MemoryOCR()
        if importlib.util.find_spec("pytesseract"):
            return _TesseractOCR()
        return _MemoryOCR()

    def recognize(self, image, languages: Sequence[str] = ("eng",)) -> List[OCRSpan]:
        return self._backend.recognize(image, languages)


__all__ = ["OCRClient", "OCRSpan"]
