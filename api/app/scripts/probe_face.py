"""Diagnose why a photograph failed analysis.

Runs the real pipeline against a file on disk and prints every stage's outcome, so a
rejection can be attributed to a specific cause instead of guessed at. Nothing is
written to the database or object storage.

    # api/ is mounted at /app, so drop the photo in the api directory:
    cp ~/Desktop/photo.jpg api/probe.jpg
    docker compose exec api python -m app.scripts.probe_face probe.jpg
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

import numpy as np

from app.analysis.landmarks import backend_status, detect_face, estimate_pose
from app.analysis.metrics.base import build_features
from app.analysis.metrics.pigmentation import estimate_ita
from app.analysis.pipeline import ANALYSIS_INTEROCULAR_PX
from app.analysis.quality import assess
from app.analysis.regions import build_regions, face_skin_mask
from app.imaging.intake import ImageRejected, normalize_upload


def _heading(text: str) -> None:
    print(f"\n{text}\n{'-' * len(text)}")


def probe(path: Path) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    _heading("Detection backends")
    for key, value in backend_status().items():
        print(f"  {key:24} {value}")

    if not path.exists():
        print(f"\nerror: {path} does not exist (paths are relative to /app)", file=sys.stderr)
        return 1

    raw = path.read_bytes()
    print(f"\nFile: {path}  ({len(raw) / 1024:.0f} KiB)")

    _heading("Intake")
    try:
        image = normalize_upload(raw)
    except ImageRejected as exc:
        print(f"  REJECTED: {exc.reason}")
        return 1
    print(f"  source format     {image.source_mime}")
    print(f"  size              {image.width}x{image.height} ({image.megapixels:.1f} MP)")
    print(f"  downscaled        {image.was_downscaled}")

    _heading("Face detection")
    anchors = detect_face(image.rgb)
    if anchors is None:
        print("  NO FACE FOUND — this is the rejection you are seeing.")
        print("\n  Most common causes, in order:")
        print("   1. The face is small in frame. Fill more of the picture.")
        print("   2. The photo is dark or backlit. Face an even light source.")
        print("   3. The face is turned, tilted, or partly out of frame.")
        print("   4. Both backends are unusable — check the section above.")
        return 1

    pose = estimate_pose(anchors)
    print(f"  backend           {anchors.backend}")
    print(f"  bounding box      {anchors.bbox}")
    print(f"  interocular       {anchors.interocular_distance:.0f} px "
          f"(analysis target {ANALYSIS_INTEROCULAR_PX:.0f})")
    print(f"  face size         {anchors.face_width:.0f} x {anchors.face_height:.0f} px")
    print(f"  pose yaw/pitch/roll  {pose.yaw:+.1f} / {pose.pitch:+.1f} / {pose.roll:+.1f}")
    print(f"  backend penalty   x{anchors.confidence_factor:.2f}")

    _heading("Regions")
    regions = build_regions(image.rgb, anchors)
    for name, region in regions.items():
        state = "ok" if region.is_measurable else "UNMEASURABLE"
        print(f"  {str(name):20} {region.pixel_count:7d} px  "
              f"coverage {region.coverage:.2f}  {state}")

    _heading("Quality")
    quality = assess(
        image.rgb, anchors, regions, original_interocular_px=anchors.interocular_distance
    )
    for signal, value in quality.signals.items():
        flag = "  <-- low" if value <= 0.6 else ""
        print(f"  {signal:20} {value:.3f}{flag}")
    print(f"\n  overall confidence  {quality.confidence:.3f}")
    if quality.hint_messages:
        print("\n  Capture hints:")
        for message in quality.hint_messages:
            print(f"   - {message}")

    _heading("Skin tone")
    features = build_features(image.rgb, scale=anchors.interocular_distance)
    skin = face_skin_mask(regions)
    ita = estimate_ita(features, skin)
    print(f"  median ITA        {ita:.1f} deg" if np.isfinite(ita) else "  median ITA  unmeasurable")

    print("\nAnalysis would have succeeded.\n")
    return 0


def main() -> None:
    if len(sys.argv) != 2:
        print(__doc__)
        raise SystemExit(2)
    raise SystemExit(probe(Path(sys.argv[1])))


if __name__ == "__main__":
    main()
