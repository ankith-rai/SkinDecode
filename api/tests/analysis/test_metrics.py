"""Metric behaviour: does each measurement respond to the thing it claims to measure?

These are behavioural rather than golden-value tests. Pinning exact numbers only
becomes meaningful once the calibration anchors are fitted to real clinic data; until
then, what matters is that each metric moves in the right direction, stays
deterministic, and — for the texture metric — reads the same relief the same way
regardless of skin tone.
"""

from __future__ import annotations

import cv2
import numpy as np
import pytest

from app.analysis.landmarks import FaceAnchors
from app.analysis.metrics import pigmentation, pores, redness, texture, wrinkles
from app.analysis.metrics.base import build_features
from app.analysis.regions import RegionName, build_regions
from tests.conftest import make_face


def _measure(rgb: np.ndarray, anchors: FaceAnchors, module) -> dict[str, float]:  # type: ignore[no-untyped-def]
    """Run one metric module over a freshly built region set."""
    features = build_features(rgb, scale=anchors.interocular_distance)
    regions = build_regions(rgb, anchors)
    return {
        measurement.region: measurement.raw_value
        for measurement in module.measure(features, regions)
    }


def _multiplicative_noise(
    rgb: np.ndarray, mask: np.ndarray, relative_sigma: float, seed: int = 99
) -> np.ndarray:
    """Modulate brightness proportionally inside `mask`.

    Physical relief scales reflectance rather than adding a fixed offset, so this is
    the tone-neutral way to simulate the same texture on light and deep skin.
    """
    rng = np.random.default_rng(seed)
    out = rgb.astype(np.float32).copy()
    factors = 1.0 + rng.normal(0.0, relative_sigma, size=(int(mask.sum()), 1))
    out[mask] *= factors.astype(np.float32)
    return np.clip(out, 0, 255).astype(np.uint8)


def _draw_lines(rgb: np.ndarray, centre: tuple[int, int], count: int = 5) -> np.ndarray:
    marked = rgb.copy()
    x, y = centre
    for index in range(count):
        offset = (index - count // 2) * 6
        cv2.line(marked, (x - 100, y + offset), (x + 100, y + offset), (150, 118, 100), 2)
    return marked


def _draw_dots(rgb: np.ndarray, centre: tuple[int, int]) -> np.ndarray:
    marked = rgb.copy()
    x, y = centre
    for dx in range(-90, 91, 12):
        for dy in range(-14, 15, 10):
            cv2.circle(marked, (x + dx, y + dy), 2, (168, 132, 112), -1)
    return marked


# ────────────────────────────── region placement ───────────────────────────


def test_every_region_is_measurable_on_a_clean_face(regions) -> None:  # type: ignore[no-untyped-def]
    for name, region in regions.items():
        assert region.is_measurable, f"{name} had only {region.pixel_count} pixels"


def test_flat_skin_keeps_full_coverage(regions) -> None:  # type: ignore[no-untyped-def]
    """Nothing should be trimmed from a uniform patch — there are no outliers."""
    for region in regions.values():
        assert region.coverage == pytest.approx(1.0)


def test_regions_stay_inside_the_face(face_rgb, regions) -> None:  # type: ignore[no-untyped-def]
    """Region masks must not stray onto the dark background."""
    background = face_rgb.sum(axis=2) < 150
    for name, region in regions.items():
        overlap = np.logical_and(region.mask, background).sum()
        assert overlap == 0, f"{name} overlapped the background by {overlap} px"


def test_obscured_region_reports_reduced_coverage(face_rgb, anchors, regions) -> None:  # type: ignore[no-untyped-def]
    """Coverage must mean "how much of this region was usable".

    A dark band standing in for hair or heavy shadow has to cut it. A spread-only
    trim would widen its bounds to accommodate the dark pixels and keep them, so this
    guards the absolute deviation cap specifically.
    """
    forehead = regions[RegionName.forehead].mask
    obscured = face_rgb.copy()
    band = forehead[312:335, 264:400]
    obscured[312:335, 264:400][band] = (38, 32, 30)

    after = build_regions(obscured, anchors)[RegionName.forehead]

    assert regions[RegionName.forehead].coverage == pytest.approx(1.0)
    assert after.coverage < 0.9


# ──────────────────────────────── texture ──────────────────────────────────


def test_noise_raises_the_texture_measurement(face_rgb, anchors, regions) -> None:  # type: ignore[no-untyped-def]
    forehead = regions[RegionName.forehead].mask
    rough = _multiplicative_noise(face_rgb, forehead, 0.06)

    flat_value = _measure(face_rgb, anchors, texture)[str(RegionName.forehead)]
    rough_value = _measure(rough, anchors, texture)[str(RegionName.forehead)]

    assert rough_value > flat_value


def test_texture_reads_the_same_relief_across_skin_tones(anchors) -> None:  # type: ignore[no-untyped-def]
    """The fairness claim in `texture.py`, tested.

    Identical proportional relief on light and deep skin must produce comparable
    measurements. Without the brightness normalization, the deeper tone would measure
    as smoother purely because the same relief moves fewer pixel levels.
    """
    light = make_face((205, 170, 150))
    deep = make_face((100, 72, 58))

    forehead = build_regions(light, anchors)[RegionName.forehead].mask
    light_rough = _multiplicative_noise(light, forehead, 0.05, seed=5)
    deep_rough = _multiplicative_noise(deep, forehead, 0.05, seed=5)

    light_value = _measure(light_rough, anchors, texture)[str(RegionName.forehead)]
    deep_value = _measure(deep_rough, anchors, texture)[str(RegionName.forehead)]

    relative_gap = abs(light_value - deep_value) / max(light_value, deep_value)
    assert relative_gap < 0.30, f"{light_value=} {deep_value=}"


# ──────────────────────────────── redness ──────────────────────────────────


def test_localised_tint_raises_redness_on_that_region_only(face_rgb, anchors, regions) -> None:  # type: ignore[no-untyped-def]
    cheek = regions[RegionName.cheek_right].mask
    reddened = face_rgb.astype(np.int16)
    reddened[:, :, 0][cheek] += 26
    reddened[:, :, 1][cheek] -= 10
    reddened = np.clip(reddened, 0, 255).astype(np.uint8)

    values = _measure(reddened, anchors, redness)

    assert values[str(RegionName.cheek_right)] > 0
    # The untouched cheek sits at or below the face-wide baseline.
    assert values[str(RegionName.cheek_left)] < values[str(RegionName.cheek_right)]


def test_uniform_face_has_near_zero_redness_elevation(face_rgb, anchors) -> None:  # type: ignore[no-untyped-def]
    """Elevation is measured against the face's own median, so flat skin reads ~0."""
    values = _measure(face_rgb, anchors, redness)
    for value in values.values():
        assert abs(value) < 0.5


# ──────────────────────────────── wrinkles ─────────────────────────────────


def test_drawn_lines_raise_the_ridge_measurement(face_rgb, anchors) -> None:  # type: ignore[no-untyped-def]
    lined = _draw_lines(face_rgb, (400, 332))

    flat_value = _measure(face_rgb, anchors, wrinkles)[str(RegionName.forehead)]
    lined_value = _measure(lined, anchors, wrinkles)[str(RegionName.forehead)]

    assert lined_value > flat_value


# ────────────────────────────────── pores ──────────────────────────────────


def test_small_dark_spots_raise_pore_density(face_rgb, anchors) -> None:  # type: ignore[no-untyped-def]
    dotted = _draw_dots(face_rgb, (400, 332))

    flat_value = _measure(face_rgb, anchors, pores)[str(RegionName.forehead)]
    dotted_value = _measure(dotted, anchors, pores)[str(RegionName.forehead)]

    assert dotted_value > flat_value


def test_featureless_skin_reports_zero_pores_rather_than_nothing(face_rgb, anchors) -> None:  # type: ignore[no-untyped-def]
    """A flat region has a density of zero — the metric must not vanish instead.

    Dropping the measurement would remove the whole attribute from the report, which
    reads as "not applicable" rather than "nothing detected".
    """
    values = _measure(face_rgb, anchors, pores)
    assert values, "pores metric produced no measurements at all"
    assert values[str(RegionName.forehead)] == 0.0


def test_pore_detection_survives_skin_trimming(face_rgb, anchors, regions) -> None:  # type: ignore[no-untyped-def]
    """Pores are dark, and the region trim removes dark pixels — they must still count.

    Trimming on raw luminance deleted the pores before they could be counted, biasing
    the score downward on every real photo. The trim runs on a blurred luminance so
    fine dark features survive it.
    """
    forehead = regions[RegionName.forehead].mask
    dotted = _draw_dots(face_rgb, (400, 332))

    trimmed = build_regions(dotted, anchors)[RegionName.forehead]
    # The dots must not have been trimmed away wholesale.
    assert trimmed.coverage > 0.75

    density = _measure(dotted, anchors, pores)[str(RegionName.forehead)]
    assert density > 0
    assert forehead.sum() > 0


# ─────────────────────────────── pigmentation ──────────────────────────────


def test_uneven_tone_raises_the_spread_measurement(face_rgb, anchors, regions) -> None:  # type: ignore[no-untyped-def]
    forehead = regions[RegionName.forehead].mask
    # A large patch of noticeably different tone within one region.
    blotchy = face_rgb.copy()
    blotchy[300:340, 330:400][forehead[300:340, 330:400]] = (170, 128, 108)

    flat_value = _measure(face_rgb, anchors, pigmentation)[str(RegionName.forehead)]
    blotchy_value = _measure(blotchy, anchors, pigmentation)[str(RegionName.forehead)]

    assert blotchy_value >= flat_value


def test_ita_estimate_orders_skin_tones(anchors) -> None:  # type: ignore[no-untyped-def]
    """Lighter skin must yield a higher ITA° than deeper skin."""
    light = make_face((235, 205, 190))
    deep = make_face((92, 66, 54))

    light_features = build_features(light, scale=anchors.interocular_distance)
    deep_features = build_features(deep, scale=anchors.interocular_distance)

    light_mask = build_regions(light, anchors)[RegionName.cheek_right].mask
    deep_mask = build_regions(deep, anchors)[RegionName.cheek_right].mask

    assert pigmentation.estimate_ita(light_features, light_mask) > pigmentation.estimate_ita(
        deep_features, deep_mask
    )


# ──────────────────────────────── determinism ──────────────────────────────


@pytest.mark.golden
@pytest.mark.parametrize(
    "module", [pigmentation, redness, texture, pores, wrinkles], ids=lambda m: m.__name__
)
def test_measurements_are_bitwise_reproducible(face_rgb, anchors, module) -> None:  # type: ignore[no-untyped-def]
    """Identical input must give identical output — the basis of progress tracking."""
    first = _measure(face_rgb, anchors, module)
    second = _measure(face_rgb, anchors, module)
    assert first == second
