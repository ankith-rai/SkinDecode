"""Pore visibility, measured as the density of small dark spots.

Method
------
Pore openings appear as dark blobs a few tenths of a millimetre across. A
difference-of-Gaussians tuned to that physical size responds to them; inverting the
response turns each pore into a local maximum, which `peak_local_max` counts.

Two choices keep the number comparable between photos:

* The detection sigma and the minimum separation between peaks are both specified
  in millimetres and converted through the face scale, so resolution does not
  change the count.
* The detection threshold is a multiple of the *face-wide* robust spread of the
  response, not a fixed constant. A flatly-lit photo and a contrasty one therefore
  yield comparable counts, where an absolute threshold would not.

The reported figure is pores per square centimetre, which is both physically
meaningful and independent of how much of the region survived skin trimming.
"""

from __future__ import annotations

import numpy as np
from skimage.feature import peak_local_max
from skimage.filters import gaussian

from app.analysis.metrics.base import ImageFeatures, RawMeasurement, robust_std
from app.analysis.regions import RegionMask, RegionName, face_skin_mask
from app.compliance.claims import MetricKey

# Physical scale of a visible pore opening.
PORE_SIGMA_MM = 0.18
# Minimum centre-to-centre distance between two counted pores.
MIN_SEPARATION_MM = 0.30
# Detection threshold, in robust standard deviations of the face-wide response.
THRESHOLD_SIGMAS = 2.2

# Floor under the detection threshold, on the 0-1 grey scale.
#
# Without it, a response with almost no variation drives the threshold to zero, every
# numerical ripple counts as a pore, and the guard against that returned no
# measurements at all — which would drop the metric out of the report entirely. A
# featureless region has a pore density of zero, which is a measurement, not a gap.
MIN_THRESHOLD = 1e-4


def measure(
    features: ImageFeatures, regions: dict[RegionName, RegionMask]
) -> list[RawMeasurement]:
    """Pore density per cm² per region. Higher raw values mean more visible pores."""
    response = pore_response(features)
    face_mask = face_skin_mask(regions)
    if face_mask.size == 0 or not face_mask.any():
        return []

    spread = robust_std(response[face_mask])
    if not np.isfinite(spread):
        return []
    threshold = max(THRESHOLD_SIGMAS * spread, MIN_THRESHOLD)

    min_distance = max(1, int(round(MIN_SEPARATION_MM * features.pixels_per_mm)))
    pixels_per_cm2 = (features.pixels_per_mm * 10.0) ** 2

    measurements: list[RawMeasurement] = []
    for name, region in regions.items():
        if not region.is_measurable:
            continue

        peaks = peak_local_max(
            response,
            min_distance=min_distance,
            threshold_abs=threshold,
            labels=region.mask.astype(np.uint8),
            exclude_border=False,
        )
        area_cm2 = region.pixel_count / pixels_per_cm2
        density = len(peaks) / area_cm2 if area_cm2 > 0 else float("nan")

        measurements.append(
            RawMeasurement(
                metric=MetricKey.pores,
                region=str(name),
                raw_value=density,
                coverage=region.coverage,
            )
        )
    return measurements


def pore_response(features: ImageFeatures) -> np.ndarray:
    """Difference-of-Gaussians at pore scale, inverted so pores are maxima."""
    pixels_per_mm = features.pixels_per_mm
    fine = max(PORE_SIGMA_MM * pixels_per_mm, 0.6)
    coarse = fine * 1.6  # standard DoG ratio approximating a Laplacian of Gaussian
    dog = gaussian(features.gray, sigma=fine) - gaussian(features.gray, sigma=coarse)
    # Pores are darker than their surroundings, so they sit in the negative lobe.
    return -dog
