"""Computer vision helpers for icon/template detection."""
from __future__ import annotations

import importlib
import importlib.util
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple


@dataclass
class IconMatch:
    label: str
    confidence: float
    bounds: Tuple[int, int, int, int]


class _BaseVision:
    def match(self, image, templates: Sequence[Tuple[str, object]]) -> List[IconMatch]:  # pragma: no cover - abstract
        raise NotImplementedError


class _OpenCVVision(_BaseVision):
    def __init__(self) -> None:
        self._cv2 = importlib.import_module("cv2")
        self._np = importlib.import_module("numpy")
        self._orb = self._cv2.ORB_create(nfeatures=1000)

    def _compute_descriptors(self, image):
        gray = image
        if hasattr(self._cv2, "cvtColor"):
            gray = self._cv2.cvtColor(image, self._cv2.COLOR_BGR2GRAY)
        keypoints, descriptors = self._orb.detectAndCompute(gray, None)
        return keypoints, descriptors

    def match(self, image, templates: Sequence[Tuple[str, object]]) -> List[IconMatch]:
        keypoints, descriptors = self._compute_descriptors(image)
        if descriptors is None:
            return []
        bf = self._cv2.BFMatcher(self._cv2.NORM_HAMMING, crossCheck=True)
        matches: List[IconMatch] = []
        for label, template in templates:
            t_keypoints, t_descriptors = self._compute_descriptors(template)
            if t_descriptors is None:
                continue
            raw_matches = bf.match(descriptors, t_descriptors)
            if not raw_matches:
                continue
            score = sum(match.distance for match in raw_matches) / (len(raw_matches) * 100.0)
            confidence = max(0.0, 1.0 - score)
            if not keypoints:
                continue
            pt = keypoints[0].pt
            matches.append(IconMatch(label=label, confidence=confidence, bounds=(int(pt[0]), int(pt[1]), int(pt[0]) + 1, int(pt[1]) + 1)))
        return matches


class _MemoryVision(_BaseVision):
    def match(self, image, templates: Sequence[Tuple[str, object]]) -> List[IconMatch]:
        return []


class VisionClient:
    def __init__(self, backend: Optional[str] = None) -> None:
        self._backend = self._resolve_backend(backend)

    def _resolve_backend(self, backend: Optional[str]) -> _BaseVision:
        if backend == "opencv":
            return _OpenCVVision()
        if backend == "memory":
            return _MemoryVision()
        if importlib.util.find_spec("cv2"):
            return _OpenCVVision()
        return _MemoryVision()

    def match(self, image, templates: Sequence[Tuple[str, object]]) -> List[IconMatch]:
        return self._backend.match(image, templates)


__all__ = ["IconMatch", "VisionClient"]
