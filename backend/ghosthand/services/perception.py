"""Perception pipeline orchestrating UIA, OCR, and vision detectors."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .anchors import AnchorCandidate, AnchorEvidence
from .ocr import OCRClient
from .uia import UIAElementSnapshot, UIANotAvailableError, UIAutomationClient
from .vision import VisionClient
from .semantic import SemanticClient


@dataclass
class PerceptionInput:
    """Context provided by the recorder for a single captured event."""

    handle: Optional[int] = None
    position: Optional[Tuple[int, int]] = None
    screenshot: Any | None = None
    templates: Sequence[Tuple[str, Any]] = field(default_factory=list)
    languages: Sequence[str] = field(default_factory=tuple)
    prompts: Sequence[str] = field(default_factory=tuple)
    payload: Dict[str, Any] = field(default_factory=dict)


class PerceptionPipeline:
    def __init__(
        self,
        *,
        uia_client: Optional[UIAutomationClient] = None,
        ocr_client: Optional[OCRClient] = None,
        vision_client: Optional[VisionClient] = None,
        semantic_client: Optional[SemanticClient] = None,
    ) -> None:
        self.uia = uia_client or UIAutomationClient()
        self.ocr = ocr_client or OCRClient()
        self.vision = vision_client or VisionClient()
        self.semantic = semantic_client or SemanticClient(enabled=False)

    def _snapshot_from_payload(self, data: Dict[str, Any] | None) -> UIAElementSnapshot | None:
        if not data:
            return None
        bounds = tuple(data.get("bounds", (0, 0, 0, 0)))
        path = data.get("path") or []
        patterns = data.get("patterns") or []
        return UIAElementSnapshot(
            name=data.get("name", ""),
            control_type=data.get("control_type", ""),
            automation_id=data.get("automation_id"),
            bounding_rectangle=(int(bounds[0]), int(bounds[1]), int(bounds[2]), int(bounds[3])),
            patterns=[str(pattern) for pattern in patterns],
            path=[str(item) for item in path],
        )

    def _capture_uia(self, info: PerceptionInput) -> UIAElementSnapshot | None:
        snapshot = None
        if info.handle is not None:
            try:
                snapshot = self.uia.capture_from_handle(info.handle)
            except UIANotAvailableError:
                snapshot = self._snapshot_from_payload(info.payload.get("uia"))
        if snapshot is None and info.position is not None:
            try:
                snapshot = self.uia.capture_from_point(info.position)
            except UIANotAvailableError:
                snapshot = self._snapshot_from_payload(info.payload.get("uia"))
        if snapshot is None:
            snapshot = self._snapshot_from_payload(info.payload.get("uia"))
        return snapshot

    def _ocr_confidence(
        self,
        screenshot: Any,
        bounds: Tuple[int, int, int, int],
        languages: Sequence[str],
    ) -> tuple[float, list[str]]:
        if screenshot is None:
            return 0.0, []
        spans = self.ocr.recognize(screenshot, languages=languages or ("eng",))
        hits: list[str] = []
        best = 0.0
        x1, y1, x2, y2 = bounds
        for span in spans:
            sx1, sy1, sx2, sy2 = span.bounds
            intersects = not (sx2 < x1 or sx1 > x2 or sy2 < y1 or sy1 > y2)
            if intersects:
                hits.append(span.text)
                best = max(best, span.confidence)
        return best, hits

    def _vision_confidence(self, screenshot: Any, templates: Sequence[Tuple[str, Any]]) -> tuple[float, list[str]]:
        if screenshot is None or not templates:
            return 0.0, []
        matches = self.vision.match(screenshot, templates)
        labels = [match.label for match in matches if match.confidence > 0.0]
        best = max([match.confidence for match in matches], default=0.0)
        return best, labels

    def _semantic_confidence(self, screenshot: Any, prompts: Sequence[str]) -> tuple[float, list[str]]:
        if not prompts:
            return 0.0, []
        matches = self.semantic.match(screenshot, prompts)
        if not matches:
            payload_labels = list(self.semantic_fallback(prompts))
            if payload_labels:
                return 0.2, payload_labels
            return 0.0, []
        return matches[0].confidence, [match.label for match in matches]

    @staticmethod
    def semantic_fallback(prompts: Sequence[str]) -> Sequence[str]:
        """Fallback semantic hints used when no model is available."""

        if not prompts:
            return ()
        return tuple(dict.fromkeys(prompts))

    def observe(self, info: PerceptionInput) -> List[AnchorCandidate]:
        snapshot = self._capture_uia(info)
        bounds = snapshot.bounding_rectangle if snapshot else tuple(info.payload.get("bounds", (0, 0, 0, 0)))
        text_score, texts = self._ocr_confidence(info.screenshot, bounds, info.languages)
        icon_score, icons = self._vision_confidence(info.screenshot, info.templates)
        semantic_score, semantic_labels = self._semantic_confidence(info.screenshot, info.prompts)
        if semantic_score == 0.0:
            semantic_score = float(info.payload.get("semantic_score", 0.0))
            if semantic_score:
                semantic_labels = list(info.payload.get("semantic_labels", []))
        geometry_bonus = float(info.payload.get("geometry_bonus", 0.0))

        sources = set()
        if snapshot:
            sources.add("tree")
        if text_score > 0:
            sources.add("text")
        if icon_score > 0:
            sources.add("icon")
        if semantic_score > 0:
            sources.add("semantic")

        evidence = AnchorEvidence(
            tree=1.0 if snapshot else 0.0,
            text=text_score,
            icon=icon_score,
            semantic=semantic_score,
            geometry_bonus=geometry_bonus,
        )
        candidate_id = info.payload.get("candidate_id") or info.payload.get("element_id")
        if not candidate_id and snapshot:
            candidate_id = snapshot.automation_id or ":".join(snapshot.path)
        metadata: Dict[str, Any] = {
            "texts": texts,
            "icons": icons,
            "uia": snapshot.__dict__ if snapshot else None,
            "payload": info.payload,
            "handle": info.handle,
            "semantic_labels": semantic_labels,
        }
        return [
            AnchorCandidate(
                candidate_id=candidate_id or "unknown",
                bounds=bounds,
                evidence=evidence,
                sources=sources,
                metadata=metadata,
            )
        ]


__all__ = ["PerceptionInput", "PerceptionPipeline"]
