"""Anchor fusion, multi-anchor voting, and safety filtering."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

DEFAULT_VOTE_THRESHOLDS: Dict[str, float] = {
    "tree": 0.45,
    "text": 0.35,
    "icon": 0.35,
    "semantic": 0.25,
}


@dataclass
class AnchorEvidence:
    """Evidence gathered from perception subsystems."""

    tree: float = 0.0
    text: float = 0.0
    icon: float = 0.0
    semantic: float = 0.0
    geometry_bonus: float = 0.0

    def clamp(self) -> "AnchorEvidence":
        return AnchorEvidence(
            tree=max(0.0, min(1.0, self.tree)),
            text=max(0.0, min(1.0, self.text)),
            icon=max(0.0, min(1.0, self.icon)),
            semantic=max(0.0, min(1.0, self.semantic)),
            geometry_bonus=self.geometry_bonus,
        )

    def contribution(self, source: str) -> float:
        return getattr(self.clamp(), source, 0.0)


@dataclass
class AnchorCandidate:
    candidate_id: str
    bounds: Tuple[int, int, int, int]
    evidence: AnchorEvidence
    sources: set[str] = field(default_factory=set)
    metadata: Dict[str, object] = field(default_factory=dict)


@dataclass
class NoClickMask:
    name: str
    bounds: Optional[Tuple[int, int, int, int]] = None
    text_like: Sequence[str] = field(default_factory=list)
    roles: Sequence[str] = field(default_factory=list)


@dataclass
class ScoredAnchor:
    candidate: AnchorCandidate
    score: float
    vote_passed: bool
    rejected_by_mask: bool
    messages: List[str] = field(default_factory=list)


def fusion_score(evidence: AnchorEvidence) -> float:
    ev = evidence.clamp()
    score = 0.5 * ev.tree + 0.2 * ev.text + 0.2 * ev.icon + 0.1 * ev.semantic + ev.geometry_bonus
    return max(0.0, min(1.0, score))


def _evaluate_vote(candidate: AnchorCandidate, thresholds: Dict[str, float]) -> tuple[bool, List[str]]:
    ev = candidate.evidence.clamp()
    satisfied = [source for source, threshold in thresholds.items() if getattr(ev, source, 0.0) >= threshold]
    if len(satisfied) >= 2:
        return True, [f"vote satisfied via {', '.join(sorted(satisfied))}"]
    missing = [f"{source}<{thresholds[source]:.2f}" for source in thresholds if source not in satisfied]
    return False, ["insufficient anchor agreement: " + ", ".join(missing)]


def _intersects(bounds_a: Tuple[int, int, int, int], bounds_b: Tuple[int, int, int, int]) -> bool:
    ax1, ay1, ax2, ay2 = bounds_a
    bx1, by1, bx2, by2 = bounds_b
    return not (ax2 <= bx1 or ax1 >= bx2 or ay2 <= by1 or ay1 >= by2)


def _matches_text(candidate: AnchorCandidate, mask: NoClickMask) -> bool:
    texts = [text.lower() for text in candidate.metadata.get("texts", [])]
    for pattern in mask.text_like:
        token = pattern.lower()
        if any(token in text for text in texts):
            return True
    if mask.roles:
        roles = [str(role).lower() for role in candidate.metadata.get("roles", [])]
        if any(role in roles for role in mask.roles):
            return True
    return False


def _apply_masks(candidate: AnchorCandidate, masks: Sequence[NoClickMask]) -> tuple[bool, List[str]]:
    reasons: List[str] = []
    for mask in masks:
        if mask.bounds and _intersects(candidate.bounds, mask.bounds):
            reasons.append(f"blocked by {mask.name} geometry overlap")
            return True, reasons
        if mask.text_like and _matches_text(candidate, mask):
            reasons.append(f"blocked by {mask.name} text rule")
            return True, reasons
    return False, reasons


def score_candidate(
    candidate: AnchorCandidate,
    *,
    thresholds: Dict[str, float] | None = None,
    masks: Sequence[NoClickMask] | None = None,
) -> ScoredAnchor:
    thresholds = thresholds or DEFAULT_VOTE_THRESHOLDS
    masks = masks or []
    score = fusion_score(candidate.evidence)
    vote_passed, vote_messages = _evaluate_vote(candidate, thresholds)
    masked, mask_messages = _apply_masks(candidate, masks)
    contributions = ", ".join(
        f"{source}={candidate.evidence.contribution(source):.2f}" for source in sorted(thresholds)
    )
    messages = [f"evidence: {contributions}"] + vote_messages + mask_messages
    return ScoredAnchor(
        candidate=candidate,
        score=score,
        vote_passed=vote_passed,
        rejected_by_mask=masked,
        messages=messages,
    )


def select_top_candidates(
    candidates: Iterable[AnchorCandidate],
    *,
    min_score: float = 0.6,
    limit: int = 5,
    thresholds: Dict[str, float] | None = None,
    masks: Sequence[NoClickMask] | None = None,
) -> List[ScoredAnchor]:
    scored = [score_candidate(candidate, thresholds=thresholds, masks=masks) for candidate in candidates]
    filtered = [item for item in scored if item.score >= min_score and item.vote_passed and not item.rejected_by_mask]
    filtered.sort(key=lambda item: item.score, reverse=True)
    return filtered[:limit]


def masks_from_configs(configs: Iterable[Dict[str, object]]) -> List[NoClickMask]:
    masks: List[NoClickMask] = []
    for config in configs:
        bounds = config.get("bounds")
        parsed_bounds = None
        if bounds:
            parsed_bounds = (int(bounds[0]), int(bounds[1]), int(bounds[2]), int(bounds[3]))
        text_like = config.get("text_like") or []
        masks.append(
            NoClickMask(
                name=config.get("name", "mask"),
                bounds=parsed_bounds,
                text_like=[str(token) for token in text_like],
                roles=[str(role).lower() for role in config.get("roles", [])],
            )
        )
    return masks


__all__ = [
    "AnchorCandidate",
    "AnchorEvidence",
    "NoClickMask",
    "ScoredAnchor",
    "DEFAULT_VOTE_THRESHOLDS",
    "fusion_score",
    "masks_from_configs",
    "score_candidate",
    "select_top_candidates",
]
