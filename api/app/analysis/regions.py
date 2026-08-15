"""Measurement regions derived from face anchors.

Regions are elliptical patches placed relative to the anchors and scaled by
interocular distance, which makes them invariant to how large the face appears in
frame. They are deliberately placed to sit on skin and to avoid eyes, eyebrows,
nostrils, and lips, since those features would otherwise dominate texture and
colour statistics.

Non-skin rejection is tone-agnostic, and scale-aware
----------------------------------------------------
A conventional skin-colour threshold (YCrCb or HSV ranges) is calibrated on light
skin and systematically mislabels deeper tones as non-skin. Instead, each region
removes pixels that are outliers relative to *its own* robust centre and spread, so
the rule adapts to whatever the baseline tone happens to be and stays comparably
reliable across the Fitzpatrick range.

Outliers, not a fixed fraction. An earlier percentile cut discarded ~14% of every
region unconditionally, which penalised clean photos and left `coverage` conveying
nothing — it read ~86% whether the region was pristine or half covered by hair.
Deviation-based bounds mean an unobscured region keeps all of its pixels and
`coverage` becomes a real signal that feeds confidence.

The decision is taken on a **blurred** luminance, which matters more than it sounds.
Pores and fine lines are themselves darker than the skin around them, so trimming on
raw luminance deletes the exact features the pore and wrinkle metrics exist to
measure — biasing both scores downward in every photo. Hair, eyebrows and cast
shadows are coarse-scale, so they survive the blur and are still excluded; fine-scale
features do not move their neighbourhood's blurred value much and are kept.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Final

import cv2
import numpy as np
from skimage.filters import gaussian

from app.analysis.landmarks import FaceAnchors, Point

OVERALL_REGION: Final = "overall"

# Trim bounds, in robust standard deviations of the region's own coarse luminance.
DARK_TRIM_SIGMAS: Final = 2.5
BRIGHT_TRIM_SIGMAS: Final = 2.5

# Floor on that spread, in 0-255 luminance levels. Below this the region is
# effectively uniform skin and nothing should be removed from it.
MIN_TRIM_SPREAD: Final = 6.0

# Hard cap on how far from the region's centre a pixel may sit and still be kept.
# Needed because a region that is half hair has a *large* spread, which would widen
# the bounds enough to accept the hair. The absolute limit cuts it regardless.
MAX_TRIM_DEVIATION: Final = 45.0

# Blur applied before the trim decision, in millimetres of skin. Chosen to sit above
# pore and fine-line width but below the scale of hair, brows, and cast shadow.
TRIM_BLUR_MM: Final = 1.5
INTEROCULAR_MM: Final = 63.0

# A region with fewer usable pixels than this is treated as unmeasurable.
MIN_REGION_PIXELS: Final = 400


class RegionName(StrEnum):
    forehead = "forehead"
    cheek_right = "cheek_right"
    cheek_left = "cheek_left"
    nose = "nose"
    periocular_right = "periocular_right"
    periocular_left = "periocular_left"
    chin = "chin"


@dataclass(frozen=True, slots=True)
class RegionMask:
    """A boolean sampling mask for one region."""

    name: RegionName
    mask: np.ndarray  # bool, shape (H, W)
    requested_pixels: int  # ellipse area before outlier trimming

    @property
    def pixel_count(self) -> int:
        return int(self.mask.sum())

    @property
    def is_measurable(self) -> bool:
        return self.pixel_count >= MIN_REGION_PIXELS

    @property
    def coverage(self) -> float:
        """Share of the placed ellipse that survived trimming.

        Low coverage means the region was largely hair, shadow, or glare — a signal
        that its measurements deserve less confidence.
        """
        if self.requested_pixels == 0:
            return 0.0
        return min(1.0, self.pixel_count / self.requested_pixels)


def build_regions(rgb: np.ndarray, anchors: FaceAnchors) -> dict[RegionName, RegionMask]:
    """Place every measurement region and trim each to usable skin pixels."""
    height, width = rgb.shape[:2]
    luminance = _luminance(rgb)
    iod = max(anchors.interocular_distance, 1.0)

    # Trim decisions are made on a coarse view of brightness, so fine dark features
    # (pores, lines) survive while coarse ones (hair, shadow) are still removed.
    trim_sigma = max((TRIM_BLUR_MM / INTEROCULAR_MM) * iod, 1.0)
    coarse_luminance = gaussian(luminance, sigma=trim_sigma, preserve_range=True)

    # Subject's right is normally at lower x, but a mirrored or turned face can
    # invert that. This sign pushes "outward" in the correct direction either way.
    outward = 1.0 if anchors.face_right[0] < anchors.face_left[0] else -1.0

    ellipses = _region_ellipses(anchors, iod, outward)

    regions: dict[RegionName, RegionMask] = {}
    for name, (centre, axes, angle) in ellipses.items():
        placed = _ellipse_mask((height, width), centre, axes, angle)
        requested = int(placed.sum())
        trimmed = _trim_to_skin(placed, coarse_luminance)
        regions[name] = RegionMask(name=name, mask=trimmed, requested_pixels=requested)
    return regions


def face_skin_mask(regions: dict[RegionName, RegionMask]) -> np.ndarray:
    """Union of every region mask — the whole-face sample."""
    masks = [region.mask for region in regions.values()]
    if not masks:
        return np.zeros((0, 0), dtype=bool)
    combined = masks[0].copy()
    for mask in masks[1:]:
        combined |= mask
    return combined


# ────────────────────────────── geometry ───────────────────────────────────


def _region_ellipses(
    anchors: FaceAnchors, iod: float, outward: float
) -> dict[RegionName, tuple[Point, tuple[float, float], float]]:
    """Ellipse (centre, semi-axes, rotation) for each region, in pixels."""
    brow_y = anchors.nasion[1] - 0.28 * iod
    forehead_span = max(brow_y - anchors.forehead_top[1], 0.25 * iod)

    eye_right = _midpoint(anchors.eye_right_outer, anchors.eye_right_inner)
    eye_left = _midpoint(anchors.eye_left_inner, anchors.eye_left_outer)
    mouth_centre = _midpoint(anchors.mouth_right, anchors.mouth_left)

    nose_span = max(anchors.nose_tip[1] - anchors.nasion[1], 0.3 * iod)
    chin_span = max(anchors.chin[1] - mouth_centre[1], 0.3 * iod)

    return {
        # Central forehead, kept clear of the brow line and the hairline.
        RegionName.forehead: (
            (anchors.nasion[0], anchors.forehead_top[1] + forehead_span * 0.55),
            (0.62 * iod, forehead_span * 0.33),
            0.0,
        ),
        # Mid-cheek, between the eye line and the mouth line, lateral to the nose.
        # Offset and width are kept inside ~0.9·iod of the face centre: a typical face
        # half-width is only about 1.0·iod, so a wider patch samples the background at
        # the jaw edge rather than skin.
        RegionName.cheek_right: (
            (
                anchors.nose_tip[0] - outward * 0.62 * iod,
                eye_right[1] + 0.62 * (anchors.mouth_right[1] - eye_right[1]),
            ),
            (0.28 * iod, 0.42 * iod),
            0.0,
        ),
        RegionName.cheek_left: (
            (
                anchors.nose_tip[0] + outward * 0.62 * iod,
                eye_left[1] + 0.62 * (anchors.mouth_left[1] - eye_left[1]),
            ),
            (0.28 * iod, 0.42 * iod),
            0.0,
        ),
        # Nose bridge and tip, stopping short of the nostrils.
        RegionName.nose: (
            (anchors.nose_tip[0], anchors.nasion[1] + nose_span * 0.52),
            (0.26 * iod, nose_span * 0.38),
            0.0,
        ),
        # Outer corner of each eye, offset down and slightly in — where fine lines
        # gather. Pulled inward rather than outward: the temple is often hair.
        RegionName.periocular_right: (
            (
                anchors.eye_right_outer[0] - outward * 0.05 * iod,
                anchors.eye_right_outer[1] + 0.28 * iod,
            ),
            (0.24 * iod, 0.18 * iod),
            0.0,
        ),
        RegionName.periocular_left: (
            (
                anchors.eye_left_outer[0] + outward * 0.05 * iod,
                anchors.eye_left_outer[1] + 0.28 * iod,
            ),
            (0.24 * iod, 0.18 * iod),
            0.0,
        ),
        # Chin below the lower lip.
        RegionName.chin: (
            (mouth_centre[0], mouth_centre[1] + chin_span * 0.58),
            (0.45 * iod, chin_span * 0.32),
            0.0,
        ),
    }


def _ellipse_mask(
    shape: tuple[int, int], centre: Point, axes: tuple[float, float], angle: float
) -> np.ndarray:
    canvas = np.zeros(shape, dtype=np.uint8)
    cx, cy = int(round(centre[0])), int(round(centre[1]))
    ax, ay = max(1, int(round(axes[0]))), max(1, int(round(axes[1])))
    cv2.ellipse(canvas, (cx, cy), (ax, ay), angle, 0, 360, color=1, thickness=-1)
    return canvas.astype(bool)


def _trim_to_skin(mask: np.ndarray, coarse_luminance: np.ndarray) -> np.ndarray:
    """Remove pixels that are outliers *for this region*, and only those.

    Bounds come from the region's own robust centre and spread rather than from a
    percentile. A percentile cut would discard a fixed fraction of every region
    whether or not anything needed discarding — which both penalised clean photos and
    made `coverage` meaningless as a measure of how obscured a region actually was.

    Three parameters make it behave:

    * `MIN_TRIM_SPREAD` floors the spread, so uniform skin keeps every pixel.
    * `MAX_TRIM_DEVIATION` caps the bounds, so a region containing a lot of hair is
      still cut — a spread-only rule would widen to accommodate the hair and keep it.
    * `coarse_luminance` is blurred, so fine dark features (pores, lines) survive
      while coarse ones (hair, brow, shadow) do not.
    """
    if not mask.any():
        return mask

    values = coarse_luminance[mask]
    centre = float(np.median(values))
    spread = max(
        1.4826 * float(np.median(np.abs(values - centre))),
        MIN_TRIM_SPREAD,
    )

    low = centre - min(DARK_TRIM_SIGMAS * spread, MAX_TRIM_DEVIATION)
    high = centre + min(BRIGHT_TRIM_SIGMAS * spread, MAX_TRIM_DEVIATION)

    # Only ever removes pixels, so `coverage` reports what was lost rather than
    # hiding it.
    return mask & (coarse_luminance >= low) & (coarse_luminance <= high)


def _luminance(rgb: np.ndarray) -> np.ndarray:
    """Rec. 601 luma, as float32 in 0-255."""
    values = rgb.astype(np.float32)
    return 0.299 * values[:, :, 0] + 0.587 * values[:, :, 1] + 0.114 * values[:, :, 2]


def _midpoint(a: Point, b: Point) -> Point:
    return ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
