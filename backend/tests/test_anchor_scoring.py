import sys
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ghosthand.services.anchors import (
    AnchorCandidate,
    AnchorEvidence,
    NoClickMask,
    fusion_score,
    score_candidate,
    select_top_candidates,
)


def test_fusion_score_respects_weights():
    evidence = AnchorEvidence(tree=1.0, text=0.5, icon=0.25, semantic=0.75, geometry_bonus=0.05)
    score = fusion_score(evidence)
    assert abs(score - (0.5 * 1.0 + 0.2 * 0.5 + 0.2 * 0.25 + 0.1 * 0.75 + 0.05)) < 1e-6


def test_select_top_candidates_filters_and_sorts():
    candidates = [
        AnchorCandidate(
            candidate_id="one",
            bounds=(0, 0, 10, 10),
            evidence=AnchorEvidence(tree=0.9, text=0.6, icon=0.2, semantic=0.1),
            sources={"tree", "text"},
            metadata={"texts": ["Save"]},
        ),
        AnchorCandidate(
            candidate_id="two",
            bounds=(10, 10, 20, 20),
            evidence=AnchorEvidence(tree=0.2, text=0.2, icon=0.2, semantic=0.2),
            sources={"tree"},
            metadata={},
        ),
        AnchorCandidate(
            candidate_id="three",
            bounds=(30, 30, 40, 40),
            evidence=AnchorEvidence(tree=0.6, text=0.6, icon=0.6, semantic=0.6),
            sources={"tree", "text", "icon"},
            metadata={},
        ),
    ]
    masks = [NoClickMask(name="danger", bounds=(5, 5, 15, 15))]
    filtered = select_top_candidates(candidates, masks=masks)
    assert all(item.vote_passed for item in filtered)
    assert all(not item.rejected_by_mask for item in filtered)
    assert filtered == sorted(filtered, key=lambda item: item.score, reverse=True)
    ids = [item.candidate.candidate_id for item in filtered]
    assert ids == ["three"]


def test_score_candidate_reports_masks_and_vote():
    candidate = AnchorCandidate(
        candidate_id="sensitive",
        bounds=(0, 0, 10, 10),
        evidence=AnchorEvidence(tree=0.8, text=0.5, icon=0.3, semantic=0.2),
        sources={"tree", "text"},
        metadata={"texts": ["Delete"]},
    )
    mask = NoClickMask(name="no-delete", text_like=["delete"])
    scored = score_candidate(candidate, masks=[mask])
    assert scored.vote_passed is True
    assert scored.rejected_by_mask is True
    assert any("no-delete" in message for message in scored.messages)
