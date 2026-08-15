"""Face detection reduced to a small set of named anchor points.

Design note
-----------
Rather than depending on exact MediaPipe mesh polygons, both backends produce the
same twelve named anchors, and `regions.py` derives every measurement region from
those. That has three consequences worth the indirection:

* The coarse fallback backend feeds the identical region code, so the pipeline
  still runs where MediaPipe's wheel or model download is unavailable.
* Region definitions stay readable and reviewable, instead of being long lists of
  mesh vertex indices nobody can verify by eye.
* Anchors are enough to estimate head pose, which feeds the confidence score.

Backends are not equivalent in quality, and the pipeline does not pretend they
are: the fallback carries an explicit confidence penalty, and which backend ran is
recorded on every scan.

Anchor names are **subject-relative** — `eye_right_outer` is the corner of the
subject's right eye, which appears on the viewer's left in a front-facing photo.
"""

from __future__ import annotations

import logging
import math
import threading
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Final

import cv2
import numpy as np

logger = logging.getLogger(__name__)

try:  # pragma: no cover - import-time capability probe
    import mediapipe as mp

    MEDIAPIPE_AVAILABLE = True
    _MEDIAPIPE_IMPORT_ERROR: str | None = None
except Exception as exc:  # noqa: BLE001 - any import failure means fall back
    MEDIAPIPE_AVAILABLE = False
    _MEDIAPIPE_IMPORT_ERROR = f"{type(exc).__name__}: {exc}"

Point = tuple[float, float]

# How much to trust geometry from each backend. The cascade fallback places
# anchors from canonical face proportions rather than measuring them, so regions
# land approximately and every score derived from them is less certain.
BACKEND_CONFIDENCE_FACTOR: Final[dict[str, float]] = {
    "mediapipe": 1.0,
    "cascade": 0.6,
}

# Standard MediaPipe FaceMesh vertex indices.
_MESH_INDICES: Final[dict[str, int]] = {
    "nose_tip": 1,
    "nasion": 168,
    "forehead_top": 10,
    "chin": 152,
    "eye_right_outer": 33,
    "eye_right_inner": 133,
    "eye_left_inner": 362,
    "eye_left_outer": 263,
    "mouth_right": 61,
    "mouth_left": 291,
    "face_right": 234,
    "face_left": 454,
}

# Canonical proportions used to synthesize anchors from a bare bounding box,
# expressed as fractions of box width/height.
_CASCADE_PROPORTIONS: Final[dict[str, Point]] = {
    "forehead_top": (0.50, 0.12),
    "nasion": (0.50, 0.35),
    "nose_tip": (0.50, 0.55),
    "chin": (0.50, 0.97),
    "eye_right_outer": (0.28, 0.38),
    "eye_right_inner": (0.42, 0.38),
    "eye_left_inner": (0.58, 0.38),
    "eye_left_outer": (0.72, 0.38),
    "mouth_right": (0.38, 0.75),
    "mouth_left": (0.62, 0.75),
    "face_right": (0.03, 0.52),
    "face_left": (0.97, 0.52),
}

_thread_state = threading.local()


@dataclass(frozen=True, slots=True)
class FaceAnchors:
    """Named facial anchor points in pixel coordinates."""

    forehead_top: Point
    nasion: Point
    nose_tip: Point
    chin: Point
    eye_right_outer: Point
    eye_right_inner: Point
    eye_left_inner: Point
    eye_left_outer: Point
    mouth_right: Point
    mouth_left: Point
    face_right: Point
    face_left: Point

    bbox: tuple[int, int, int, int]  # x, y, w, h
    backend: str
    image_size: tuple[int, int]  # width, height

    @property
    def confidence_factor(self) -> float:
        return BACKEND_CONFIDENCE_FACTOR.get(self.backend, 0.5)

    @property
    def interocular_distance(self) -> float:
        """Distance between eye centres — the natural scale unit for a face."""
        right = _midpoint(self.eye_right_outer, self.eye_right_inner)
        left = _midpoint(self.eye_left_inner, self.eye_left_outer)
        return _distance(right, left)

    @property
    def face_width(self) -> float:
        return _distance(self.face_right, self.face_left)

    @property
    def face_height(self) -> float:
        return _distance(self.forehead_top, self.chin)


@dataclass(frozen=True, slots=True)
class FacePose:
    """Rough head orientation, in degrees, estimated from anchor geometry.

    These are not calibrated 3-D pose angles; they are monotonic indicators good
    enough to penalise confidence when a face is turned or tilted away from square.
    """

    yaw: float    # + = subject turned toward viewer's right
    pitch: float  # + = chin raised
    roll: float   # + = head tilted clockwise in frame

    @property
    def off_axis_magnitude(self) -> float:
        return math.sqrt(self.yaw**2 + self.pitch**2 + self.roll**2)


def detect_face(rgb: np.ndarray) -> FaceAnchors | None:
    """Locate a single face, preferring MediaPipe and falling back to a cascade.

    Returns None when no face is found, which callers treat as a rejected upload
    rather than a failure. Each step logs its outcome: a silent fall-through made a
    broken MediaPipe install indistinguishable from a photo with no face in it.
    """
    height, width = rgb.shape[:2]

    if MEDIAPIPE_AVAILABLE:
        anchors = _detect_with_mediapipe(rgb)
        if anchors is not None:
            return anchors
        logger.info("MediaPipe found no face in a %dx%d image; trying cascade", width, height)
    else:
        logger.warning(
            "MediaPipe is not importable (%s); using cascade detection",
            _MEDIAPIPE_IMPORT_ERROR or "unknown reason",
        )

    anchors = _detect_with_cascade(rgb)
    if anchors is None:
        logger.warning("No face detected by any backend in a %dx%d image", width, height)
    return anchors


def backend_status() -> dict[str, Any]:
    """Report which backends are actually *usable*, not merely importable.

    Importing MediaPipe and successfully constructing its graph are different things,
    and only the second one detects faces. Reporting the first as if it were the second
    is what made a detection failure look like a bad photo.

    Memoized: availability cannot change during the process lifetime, and the container
    healthcheck polls every ten seconds — re-probing each time re-attempted both loads
    and filled the log with the same two failures forever.
    """
    return dict(_compute_backend_status())


@lru_cache(maxsize=1)
def _compute_backend_status() -> tuple[tuple[str, Any], ...]:
    mediapipe_usable = False
    mediapipe_error: str | None = _MEDIAPIPE_IMPORT_ERROR
    if MEDIAPIPE_AVAILABLE:
        try:
            mediapipe_usable = _get_face_mesh() is not None
            if not mediapipe_usable:
                mediapipe_error = "FaceMesh could not be constructed"
        except Exception as exc:  # noqa: BLE001 - reporting path must not raise
            mediapipe_error = f"{type(exc).__name__}: {exc}"

    cascade_usable = _get_cascade() is not None

    # Returned as a tuple of pairs so the cached value stays immutable.
    return (
        ("mediapipe_importable", MEDIAPIPE_AVAILABLE),
        ("mediapipe_usable", mediapipe_usable),
        ("mediapipe_error", mediapipe_error),
        ("cascade_usable", cascade_usable),
        (
            "effective_backend",
            "mediapipe" if mediapipe_usable else ("cascade" if cascade_usable else "none"),
        ),
    )


# Point fields, in the order `FaceAnchors` declares them.
_ANCHOR_FIELDS: Final[tuple[str, ...]] = (
    "forehead_top",
    "nasion",
    "nose_tip",
    "chin",
    "eye_right_outer",
    "eye_right_inner",
    "eye_left_inner",
    "eye_left_outer",
    "mouth_right",
    "mouth_left",
    "face_right",
    "face_left",
)


def scale_anchors(anchors: FaceAnchors, factor: float) -> FaceAnchors:
    """Return `anchors` with every point scaled by `factor`.

    Used when the pipeline resizes an image to a standard face scale: rescaling the
    existing geometry is both cheaper and more consistent than re-running detection
    on the resized image, which could land on slightly different landmarks.
    """
    scaled_points = {
        name: _scale_point(getattr(anchors, name), factor) for name in _ANCHOR_FIELDS
    }
    x, y, w, h = anchors.bbox
    width, height = anchors.image_size

    return FaceAnchors(
        bbox=(
            int(round(x * factor)),
            int(round(y * factor)),
            max(1, int(round(w * factor))),
            max(1, int(round(h * factor))),
        ),
        backend=anchors.backend,
        image_size=(int(round(width * factor)), int(round(height * factor))),
        **scaled_points,  # type: ignore[arg-type]
    )


def estimate_pose(anchors: FaceAnchors) -> FacePose:
    """Estimate yaw, pitch, and roll from anchor asymmetry."""
    eye_right = _midpoint(anchors.eye_right_outer, anchors.eye_right_inner)
    eye_left = _midpoint(anchors.eye_left_inner, anchors.eye_left_outer)

    # Roll: tilt of the inter-eye line.
    roll = math.degrees(math.atan2(eye_left[1] - eye_right[1], eye_left[0] - eye_right[0]))

    # Yaw: the nose sits mid-way between the face edges when square on. Its
    # horizontal offset, scaled by half the face width, indicates turn.
    face_centre_x = (anchors.face_right[0] + anchors.face_left[0]) / 2
    half_width = max(anchors.face_width / 2, 1e-6)
    yaw = math.degrees(math.asin(_clamp((anchors.nose_tip[0] - face_centre_x) / half_width, -1, 1)))

    # Pitch: nose tip normally sits ~40% of the way from nasion to chin. Deviation
    # from that fraction indicates the chin being raised or lowered.
    vertical_span = max(anchors.chin[1] - anchors.nasion[1], 1e-6)
    nose_fraction = (anchors.nose_tip[1] - anchors.nasion[1]) / vertical_span
    pitch = (nose_fraction - 0.40) * 90.0

    return FacePose(yaw=yaw, pitch=pitch, roll=roll)


# ─────────────────────────────── backends ──────────────────────────────────


def _detect_with_mediapipe(rgb: np.ndarray) -> FaceAnchors | None:
    mesh = _get_face_mesh()
    if mesh is None:
        return None

    # MediaPipe expects contiguous uint8 RGB.
    result = mesh.process(np.ascontiguousarray(rgb))
    faces = getattr(result, "multi_face_landmarks", None)
    if not faces:
        return None

    height, width = rgb.shape[:2]
    landmarks = faces[0].landmark

    points: dict[str, Point] = {}
    for name, index in _MESH_INDICES.items():
        if index >= len(landmarks):  # pragma: no cover - unexpected model output
            logger.warning("MediaPipe returned only %d landmarks", len(landmarks))
            return None
        landmark = landmarks[index]
        points[name] = (landmark.x * width, landmark.y * height)

    xs = [landmark.x * width for landmark in landmarks]
    ys = [landmark.y * height for landmark in landmarks]
    x0, y0 = max(0, int(min(xs))), max(0, int(min(ys)))
    x1, y1 = min(width, int(max(xs))), min(height, int(max(ys)))

    return FaceAnchors(
        bbox=(x0, y0, max(1, x1 - x0), max(1, y1 - y0)),
        backend="mediapipe",
        image_size=(width, height),
        **points,  # type: ignore[arg-type]
    )


def _detect_with_cascade(rgb: np.ndarray) -> FaceAnchors | None:
    classifier = _get_cascade()
    if classifier is None:  # pragma: no cover - OpenCV data files missing
        return None

    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    gray = cv2.equalizeHist(gray)

    # Scaled to the image rather than fixed: a 120px floor silently refused to look
    # for faces that were perfectly measurable in a smaller frame.
    height, width = gray.shape[:2]
    smallest = max(60, min(width, height) // 10)

    detections = classifier.detectMultiScale(
        gray, scaleFactor=1.1, minNeighbors=5, minSize=(smallest, smallest)
    )
    if len(detections) == 0:
        return None

    # Largest detection wins — the subject is the closest face.
    x, y, w, h = max(detections, key=lambda box: int(box[2]) * int(box[3]))
    height, width = rgb.shape[:2]

    points: dict[str, Point] = {
        name: (x + fx * w, y + fy * h) for name, (fx, fy) in _CASCADE_PROPORTIONS.items()
    }

    return FaceAnchors(
        bbox=(int(x), int(y), int(w), int(h)),
        backend="cascade",
        image_size=(width, height),
        **points,  # type: ignore[arg-type]
    )


def _get_face_mesh() -> Any | None:
    """One FaceMesh per thread: the object is stateful and not thread-safe.

    Reused across calls because construction dominates per-image cost.
    """
    if not MEDIAPIPE_AVAILABLE:
        return None
    mesh = getattr(_thread_state, "face_mesh", None)
    if mesh is None:
        try:
            mesh = mp.solutions.face_mesh.FaceMesh(
                static_image_mode=True,
                max_num_faces=1,
                refine_landmarks=True,
                min_detection_confidence=0.5,
            )
        except Exception as exc:  # noqa: BLE001 - model unavailable at runtime
            logger.warning("MediaPipe FaceMesh could not be constructed: %s", exc)
            return None
        _thread_state.face_mesh = mesh
    return mesh


def _cascade_candidate_paths() -> list[Path]:
    """Every plausible location for the frontal-face cascade, in preference order.

    The headless OpenCV wheel does not ship `cv2/data`, so relying on
    `cv2.data.haarcascades` alone left the fallback detector permanently broken — and
    because `CascadeClassifier` reports a missing file only through an OpenCV log line,
    not an exception, it failed silently. The Debian `opencv-data` package installed in
    the image provides the system path below.
    """
    names = ("haarcascade_frontalface_default.xml", "haarcascade_frontalface_alt2.xml")
    roots: list[Path] = []

    data = getattr(cv2, "data", None)
    haarcascades = getattr(data, "haarcascades", None) if data is not None else None
    if haarcascades:
        roots.append(Path(haarcascades))

    roots.append(Path(cv2.__file__).parent / "data")
    roots.append(Path("/usr/share/opencv4/haarcascades"))
    roots.append(Path("/usr/share/opencv/haarcascades"))

    return [root / name for root in roots for name in names]


def _get_cascade() -> cv2.CascadeClassifier | None:
    classifier = getattr(_thread_state, "cascade", None)
    if classifier is not None:
        return classifier

    for candidate in _cascade_candidate_paths():
        # Checked before constructing: passing a missing path to CascadeClassifier
        # emits an OpenCV error to stderr on every attempt without raising.
        if not candidate.is_file():
            continue
        loaded = cv2.CascadeClassifier(str(candidate))
        if not loaded.empty():
            logger.info("Loaded fallback face cascade from %s", candidate)
            _thread_state.cascade = loaded
            return loaded

    logger.warning(
        "No usable Haar cascade found; searched: %s",
        ", ".join(str(path) for path in _cascade_candidate_paths()),
    )
    return None


# ──────────────────────────────── helpers ──────────────────────────────────


def _midpoint(a: Point, b: Point) -> Point:
    return ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)


def _scale_point(point: Point, factor: float) -> Point:
    return (point[0] * factor, point[1] * factor)


def _distance(a: Point, b: Point) -> float:
    return math.dist(a, b)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))
