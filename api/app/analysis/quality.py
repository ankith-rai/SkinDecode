"""Image quality assessment — the source of every confidence number.

Confidence in this application is measured, not asserted. Each signal below is
computed from the image, mapped to 0-1, and combined into the scan's confidence.
When a photo is dark, soft, side-lit, or off-angle, the reported confidence falls
and the report says so.

Signals
-------
* **sharpness** — variance of the Laplacian over face pixels, scaled by face size.
* **exposure** — median brightness of face skin, penalised at both extremes.
* **clipping** — fraction of face pixels crushed to black or blown to white, where
  no detail survives to measure.
* **uniformity** — brightness difference between the two cheeks, which detects the
  side lighting that would otherwise register as real asymmetry.
* **pose** — how far off square the head is, from anchor geometry.
* **resolution** — interocular distance in the *original* image, before the
  pipeline's normalising resize, since that is the real detail available.
* **coverage** — how much of the placed regions survived skin trimming.

Combination
-----------
A weighted **geometric** mean, not arithmetic: one badly failed signal should drag
confidence down rather than be averaged away by six good ones. A photo that is
perfectly sharp but half in shadow is not a reliable photo.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Final

import cv2
import numpy as np

from app.analysis.landmarks import FaceAnchors, FacePose, estimate_pose
from app.analysis.regions import RegionMask, RegionName, face_skin_mask
from app.compliance.claims import CAPTURE_HINTS

# Weight of each signal in the geometric mean.
SIGNAL_WEIGHTS: Final[dict[str, float]] = {
    "sharpness": 1.3,
    "exposure": 1.0,
    "clipping": 0.8,
    "uniformity": 1.2,
    "pose": 1.2,
    "resolution": 1.0,
    "coverage": 1.0,
}

# A signal at or below this triggers its capture hint.
HINT_THRESHOLD: Final = 0.6

# Stand-in for a signal that could not be determined. Mid-range: it should neither
# reward nor punish, but it does keep confidence honest about the uncertainty.
UNKNOWN_SIGNAL_VALUE: Final = 0.5

# Sharpness: normalised Laplacian variance at which a photo counts as fully sharp.
_SHARPNESS_TARGET: Final = 55.0
# Interocular distance, in original-image pixels, for full resolution credit.
_RESOLUTION_TARGET_PX: Final = 260.0
# Ideal median face brightness (0-255) and the tolerance either side.
_EXPOSURE_IDEAL: Final = 135.0
_EXPOSURE_TOLERANCE: Final = 65.0
# Cheek brightness difference, as a fraction, at which lighting is fully uneven.
_UNIFORMITY_LIMIT: Final = 0.30
# Off-axis magnitude, in degrees, at which pose is fully penalised.
_POSE_LIMIT: Final = 28.0


@dataclass(frozen=True, slots=True)
class QualityAssessment:
    """Per-signal quality scores, the combined confidence, and any capture hints."""

    signals: dict[str, float]
    confidence: float
    pose: FacePose
    hints: list[str] = field(default_factory=list)

    @property
    def hint_messages(self) -> list[str]:
        """Patient-facing hint text, resolved from the central claims file."""
        return [CAPTURE_HINTS[key] for key in self.hints if key in CAPTURE_HINTS]

    def as_json(self) -> dict[str, object]:
        """Serializable form for `Scan.quality`."""
        return {
            "signals": {name: round(value, 4) for name, value in self.signals.items()},
            "confidence": round(self.confidence, 4),
            "pose": {
                "yaw": round(self.pose.yaw, 2),
                "pitch": round(self.pose.pitch, 2),
                "roll": round(self.pose.roll, 2),
            },
            "hints": self.hints,
        }


def assess(
    rgb: np.ndarray,
    anchors: FaceAnchors,
    regions: dict[RegionName, RegionMask],
    *,
    original_interocular_px: float,
) -> QualityAssessment:
    """Measure every quality signal and combine them into one confidence value."""
    skin = face_skin_mask(regions)
    pose = estimate_pose(anchors)

    # None means "could not be determined", which is different from "bad". It still
    # lowers confidence, but must not produce a hint telling the patient to fix
    # lighting that was never measured.
    uniformity = _uniformity(rgb, regions)

    signals = {
        "sharpness": _sharpness(rgb, anchors),
        "exposure": _exposure(rgb, skin),
        "clipping": _clipping(rgb, skin),
        "uniformity": UNKNOWN_SIGNAL_VALUE if uniformity is None else uniformity,
        "pose": _pose_score(pose),
        "resolution": _resolution(original_interocular_px),
        "coverage": _coverage(regions),
    }

    confidence = _weighted_geometric_mean(signals)
    hints = [
        name
        for name, value in signals.items()
        if value <= HINT_THRESHOLD and not (name == "uniformity" and uniformity is None)
    ]

    return QualityAssessment(
        signals=signals,
        confidence=confidence,
        pose=pose,
        hints=_expand_hint_keys(hints, signals, rgb, skin),
    )


# ─────────────────────────── individual signals ────────────────────────────


def _sharpness(rgb: np.ndarray, anchors: FaceAnchors) -> float:
    """Laplacian variance inside the face box, normalised for face size.

    Restricted to the face because a sharp background behind a soft face would
    otherwise read as a sharp photo.
    """
    x, y, w, h = anchors.bbox
    height, width = rgb.shape[:2]
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(width, x + w), min(height, y + h)
    if x1 <= x0 or y1 <= y0:  # pragma: no cover - degenerate box
        return 0.0

    crop = cv2.cvtColor(rgb[y0:y1, x0:x1], cv2.COLOR_RGB2GRAY)
    variance = float(cv2.Laplacian(crop, cv2.CV_64F).var())

    # Larger faces spread the same detail over more pixels, lowering the variance,
    # so normalise by the face scale before comparing against the target.
    scale_factor = max(anchors.interocular_distance / _RESOLUTION_TARGET_PX, 0.25)
    normalized = variance / scale_factor
    return float(np.clip(normalized / _SHARPNESS_TARGET, 0.0, 1.0))


def _exposure(rgb: np.ndarray, skin: np.ndarray) -> float:
    """Penalise face brightness that is far from ideal in either direction."""
    if not skin.any():
        return 0.0
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    median = float(np.median(gray[skin]))
    deviation = abs(median - _EXPOSURE_IDEAL) / _EXPOSURE_TOLERANCE
    return float(np.clip(1.0 - deviation, 0.0, 1.0))


def _clipping(rgb: np.ndarray, skin: np.ndarray) -> float:
    """Fraction of face pixels with no recoverable detail, inverted to a score."""
    if not skin.any():
        return 0.0
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)[skin]
    clipped = float(np.mean((gray <= 2) | (gray >= 253)))
    # 10% clipped face pixels is treated as fully unusable for this signal.
    return float(np.clip(1.0 - clipped / 0.10, 0.0, 1.0))


def _uniformity(rgb: np.ndarray, regions: dict[RegionName, RegionMask]) -> float | None:
    """Compare cheek brightness to detect side lighting.

    Returns None when neither cheek could be measured — the honest answer is "unknown",
    and the low `coverage` signal will already be reporting the underlying problem.
    """
    right = regions.get(RegionName.cheek_right)
    left = regions.get(RegionName.cheek_left)
    if right is None or left is None or not right.is_measurable or not left.is_measurable:
        return None

    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    right_mean = float(np.mean(gray[right.mask]))
    left_mean = float(np.mean(gray[left.mask]))
    average = max((right_mean + left_mean) / 2.0, 1.0)

    difference = abs(right_mean - left_mean) / average
    return float(np.clip(1.0 - difference / _UNIFORMITY_LIMIT, 0.0, 1.0))


def _pose_score(pose: FacePose) -> float:
    return float(np.clip(1.0 - pose.off_axis_magnitude / _POSE_LIMIT, 0.0, 1.0))


def _resolution(original_interocular_px: float) -> float:
    if not np.isfinite(original_interocular_px) or original_interocular_px <= 0:
        return 0.0
    return float(np.clip(original_interocular_px / _RESOLUTION_TARGET_PX, 0.0, 1.0))


def _coverage(regions: dict[RegionName, RegionMask]) -> float:
    if not regions:
        return 0.0
    return float(np.clip(np.mean([region.coverage for region in regions.values()]), 0.0, 1.0))


# ──────────────────────────────── combining ────────────────────────────────


def _weighted_geometric_mean(signals: dict[str, float]) -> float:
    """Weighted geometric mean, so a single failed signal dominates."""
    total_weight = 0.0
    accumulated = 0.0
    for name, value in signals.items():
        weight = SIGNAL_WEIGHTS.get(name, 1.0)
        # Floor at a small positive value: a zeroed signal should crush confidence
        # without making the whole product exactly zero and losing all gradation.
        accumulated += weight * np.log(max(value, 0.02))
        total_weight += weight

    if total_weight == 0:  # pragma: no cover - guards a misconfigured table
        return 0.0
    return float(np.clip(np.exp(accumulated / total_weight), 0.0, 1.0))


def _expand_hint_keys(
    triggered: list[str],
    signals: dict[str, float],
    rgb: np.ndarray,
    skin: np.ndarray,
) -> list[str]:
    """Resolve `exposure` into its directional hint; pass other keys through."""
    hints: list[str] = []
    for name in triggered:
        if name != "exposure":
            hints.append(name)
            continue
        if not skin.any():
            hints.append("exposure_low")
            continue
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        median = float(np.median(gray[skin]))
        hints.append("exposure_low" if median < _EXPOSURE_IDEAL else "exposure_high")
    return hints
