"""Quality signals and the confidence they produce.

Assertions are comparative rather than absolute: a synthetic flat image has almost no
high-frequency content, so its sharpness score is legitimately near zero. What matters
is that each signal moves the right way when the photo gets worse.
"""

from __future__ import annotations

import cv2
import numpy as np
import pytest

from app.analysis.quality import HINT_THRESHOLD, assess
from app.analysis.regions import RegionName, build_regions
from app.compliance.claims import CAPTURE_HINTS
from tests.conftest import make_face

GOOD_RESOLUTION = 260.0


def _textured_face(brightness: tuple[int, int, int] = (200, 165, 145)) -> np.ndarray:
    """A face with fine detail, so sharpness has something to measure."""
    rng = np.random.default_rng(3)
    face = make_face(brightness).astype(np.float32)
    noise = rng.normal(0.0, 6.0, size=face.shape).astype(np.float32)
    return np.clip(face + noise, 0, 255).astype(np.uint8)


def _assess(rgb: np.ndarray, anchors, resolution: float = GOOD_RESOLUTION):  # type: ignore[no-untyped-def]
    return assess(rgb, anchors, build_regions(rgb, anchors), original_interocular_px=resolution)


def test_dark_photo_lowers_the_exposure_signal(anchors) -> None:  # type: ignore[no-untyped-def]
    bright = _assess(_textured_face((200, 165, 145)), anchors)
    dark = _assess(_textured_face((45, 35, 30)), anchors)

    assert dark.signals["exposure"] < bright.signals["exposure"]
    assert dark.confidence < bright.confidence


def test_dark_photo_produces_the_directional_exposure_hint(anchors) -> None:  # type: ignore[no-untyped-def]
    dark = _assess(_textured_face((40, 32, 28)), anchors)
    assert "exposure_low" in dark.hints
    assert CAPTURE_HINTS["exposure_low"] in dark.hint_messages


def test_bright_photo_produces_the_overexposure_hint(anchors) -> None:  # type: ignore[no-untyped-def]
    blown = _assess(_textured_face((250, 246, 243)), anchors)
    assert "exposure_high" in blown.hints


def test_blur_lowers_the_sharpness_signal(anchors) -> None:  # type: ignore[no-untyped-def]
    sharp_face = _textured_face()
    blurred = cv2.GaussianBlur(sharp_face, (0, 0), 4.0)

    assert _assess(blurred, anchors).signals["sharpness"] < _assess(sharp_face, anchors).signals[
        "sharpness"
    ]


def test_side_lighting_lowers_the_uniformity_signal(anchors) -> None:  # type: ignore[no-untyped-def]
    """Cheek-to-cheek brightness difference must be caught, not read as asymmetry."""
    even = _textured_face()
    side_lit = even.astype(np.float32)
    side_lit[:, : even.shape[1] // 2] *= 0.55
    side_lit = np.clip(side_lit, 0, 255).astype(np.uint8)

    assert _assess(side_lit, anchors).signals["uniformity"] < _assess(even, anchors).signals[
        "uniformity"
    ]


def test_small_face_in_frame_lowers_the_resolution_signal(anchors) -> None:  # type: ignore[no-untyped-def]
    face = _textured_face()
    close_up = _assess(face, anchors, resolution=GOOD_RESOLUTION)
    far_away = _assess(face, anchors, resolution=70.0)

    assert far_away.signals["resolution"] < close_up.signals["resolution"]
    assert far_away.confidence < close_up.confidence


def test_clipped_pixels_lower_the_clipping_signal(anchors) -> None:  # type: ignore[no-untyped-def]
    face = _textured_face()
    blown = face.copy()
    blown[400:600, 300:500] = 255

    assert _assess(blown, anchors).signals["clipping"] < _assess(face, anchors).signals[
        "clipping"
    ]


def test_one_bad_signal_drags_confidence_down(anchors) -> None:  # type: ignore[no-untyped-def]
    """The geometric mean must not let six good signals average away one failure."""
    good = _assess(_textured_face(), anchors)

    side_lit = _textured_face().astype(np.float32)
    side_lit[:, : side_lit.shape[1] // 2] *= 0.4
    bad_uniformity = _assess(np.clip(side_lit, 0, 255).astype(np.uint8), anchors)

    assert bad_uniformity.confidence < good.confidence * 0.9


def test_hints_only_fire_below_the_threshold(anchors) -> None:  # type: ignore[no-untyped-def]
    result = _assess(_textured_face(), anchors)
    for name, value in result.signals.items():
        if value > HINT_THRESHOLD:
            assert name not in result.hints


def test_every_hint_key_resolves_to_copy(anchors) -> None:  # type: ignore[no-untyped-def]
    """A hint the pipeline can emit but the claims file lacks would show blank."""
    dark_tiny = _assess(_textured_face((38, 30, 26)), anchors, resolution=50.0)
    for key in dark_tiny.hints:
        assert key in CAPTURE_HINTS, key


def test_unmeasurable_cheeks_do_not_produce_a_lighting_hint(anchors) -> None:  # type: ignore[no-untyped-def]
    """"Could not measure" must not be reported as "your lighting is uneven".

    The low coverage signal already reports the real problem; telling the patient to
    move a lamp would send them to fix something that was never measured.
    """
    from app.analysis.quality import UNKNOWN_SIGNAL_VALUE, assess

    face = _textured_face()
    regions = build_regions(face, anchors)
    del regions[RegionName.cheek_right]
    del regions[RegionName.cheek_left]

    result = assess(face, anchors, regions, original_interocular_px=GOOD_RESOLUTION)

    assert result.signals["uniformity"] == UNKNOWN_SIGNAL_VALUE
    assert "uniformity" not in result.hints


def test_serialized_quality_is_json_safe(anchors) -> None:  # type: ignore[no-untyped-def]
    """`Scan.quality` is JSONB, so every value must round-trip as JSON."""
    import json

    payload = _assess(_textured_face(), anchors).as_json()
    assert json.loads(json.dumps(payload)) == payload
    assert set(payload) == {"signals", "confidence", "pose", "hints"}


def test_confidence_stays_within_bounds(anchors) -> None:  # type: ignore[no-untyped-def]
    for face in (_textured_face(), _textured_face((30, 24, 20)), _textured_face((252, 250, 248))):
        confidence = _assess(face, anchors).confidence
        assert 0.0 <= confidence <= 1.0
