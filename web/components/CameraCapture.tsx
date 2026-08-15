"use client";

import { useCallback, useEffect, useRef, useState } from "react";

/**
 * Live camera capture.
 *
 * Mirroring — the subtle part
 * ---------------------------
 * The preview is mirrored in CSS so self-view feels natural, but the captured frame
 * is drawn straight from the video element, which is *not* mirrored. That distinction
 * is load-bearing: region names in the analysis are subject-relative, so capturing a
 * flipped frame would file a finding on the right cheek when it was on the left. A
 * CSS transform never reaches the canvas, so the capture is correct by construction —
 * do not add a flip in `drawImage` to "match" the preview.
 *
 * Secure context
 * --------------
 * `getUserMedia` is only available in a secure context. `localhost` counts, so this
 * works in development and on a clinic machine browsing locally. It will *not* work
 * over plain HTTP to a LAN IP address, which is why the file-input path stays as a
 * fallback rather than being replaced.
 *
 * Camera choice
 * -------------
 * Where several cameras exist the user picks. This matters on a clinic tablet: staff
 * photograph the patient, so the rear camera — usually far better than the
 * front-facing one — is the right choice, and its lower resolution otherwise shows up
 * as a reduced-confidence score.
 */

interface CameraDevice {
  deviceId: string;
  label: string;
}

/** Whether live capture is possible in this browser and context. */
export function useCameraSupport(): boolean {
  const [isSupported, setSupported] = useState(false);

  useEffect(() => {
    // Checked in an effect rather than during render: `navigator` does not exist
    // during server rendering, and a render-time check would hydrate inconsistently.
    setSupported(
      typeof navigator !== "undefined" &&
        typeof navigator.mediaDevices?.getUserMedia === "function" &&
        window.isSecureContext,
    );
  }, []);

  return isSupported;
}

/**
 * Detect a frame with essentially no content.
 *
 * A camera that has opened but not warmed up delivers solid black, and some drivers
 * deliver solid grey. Sampling a coarse grid and measuring the spread of luminance is
 * enough to tell that apart from any real scene, and costs nothing.
 */
function isBlankFrame(
  context: CanvasRenderingContext2D,
  width: number,
  height: number,
): boolean {
  const STEPS = 16;
  const samples: number[] = [];

  for (let row = 0; row < STEPS; row += 1) {
    for (let column = 0; column < STEPS; column += 1) {
      const x = Math.floor(((column + 0.5) / STEPS) * width);
      const y = Math.floor(((row + 0.5) / STEPS) * height);
      const [r = 0, g = 0, b = 0] = context.getImageData(x, y, 1, 1).data;
      samples.push(0.299 * r + 0.587 * g + 0.114 * b);
    }
  }

  const mean = samples.reduce((total, value) => total + value, 0) / samples.length;
  const variance =
    samples.reduce((total, value) => total + (value - mean) ** 2, 0) / samples.length;

  // A real scene, however flat, varies far more than this across the whole frame.
  return Math.sqrt(variance) < 3;
}

function describeError(error: unknown): string {
  const name = error instanceof Error ? error.name : "";
  switch (name) {
    case "NotAllowedError":
    case "SecurityError":
      return "Camera access was blocked. Allow it in your browser's address bar, then try again.";
    case "NotFoundError":
    case "OverconstrainedError":
      return "No camera was found on this device.";
    case "NotReadableError":
      return "The camera is in use by another application. Close it and try again.";
    default:
      return "The camera could not be started.";
  }
}

export function CameraCapture({
  onCapture,
  onCancel,
}: {
  onCapture: (file: File) => void;
  onCancel: () => void;
}) {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);

  const [devices, setDevices] = useState<CameraDevice[]>([]);
  const [deviceId, setDeviceId] = useState<string | undefined>(undefined);
  const [error, setError] = useState<string | null>(null);
  const [isReady, setReady] = useState(false);

  const stop = useCallback(() => {
    // Releasing every track is what actually turns the camera indicator off. Leaving
    // a live stream running in a treatment room would be its own kind of problem.
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    setReady(false);
  }, []);

  useEffect(() => {
    let cancelled = false;

    async function start() {
      setError(null);
      stop();

      try {
        const stream = await navigator.mediaDevices.getUserMedia({
          video: {
            // Ask for detail: the analysis measures pores and fine lines, and a
            // low-resolution frame is measurable but scores lower confidence.
            width: { ideal: 1920 },
            height: { ideal: 1080 },
            ...(deviceId ? { deviceId: { exact: deviceId } } : { facingMode: "user" }),
          },
          audio: false,
        });

        if (cancelled) {
          stream.getTracks().forEach((track) => track.stop());
          return;
        }

        streamRef.current = stream;
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
          try {
            await videoRef.current.play();
          } catch {
            // Autoplay was refused; the muted+playsInline attributes normally
            // prevent this, and the user can still press capture once it renders.
          }
        }
        setReady(true);

        // Device labels are only populated after permission is granted, so this
        // enumeration deliberately runs after getUserMedia rather than before.
        const found = await navigator.mediaDevices.enumerateDevices();
        if (cancelled) return;
        setDevices(
          found
            .filter((device) => device.kind === "videoinput")
            .map((device, index) => ({
              deviceId: device.deviceId,
              label: device.label || `Camera ${index + 1}`,
            })),
        );
      } catch (caught) {
        if (!cancelled) setError(describeError(caught));
      }
    }

    void start();

    return () => {
      cancelled = true;
      stop();
    };
  }, [deviceId, stop]);

  function capture() {
    const video = videoRef.current;
    if (!video || !video.videoWidth || !video.videoHeight) {
      setError("The camera is still starting. Try again in a moment.");
      return;
    }
    // videoWidth becomes non-zero as soon as metadata arrives, which is well before
    // any pixels are being delivered — so it alone is not enough to know the frame
    // has content. HAVE_CURRENT_DATA is the first state where it does.
    if (video.readyState < 2) {
      setError("The camera has not sent a frame yet. Wait for the preview, then try again.");
      return;
    }

    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;

    const context = canvas.getContext("2d");
    if (!context) {
      setError("This browser could not capture a still frame.");
      return;
    }

    // Drawn unmirrored on purpose — see the note at the top of this file.
    context.drawImage(video, 0, 0, canvas.width, canvas.height);

    if (isBlankFrame(context, canvas.width, canvas.height)) {
      // A structurally valid but empty frame would reach the API and come back as
      // "no face could be found", which sends the user to fix their lighting when the
      // real problem is that the camera had not warmed up.
      setError(
        "The camera returned an empty frame. Wait until you can see yourself in the " +
          "preview, then take the photo.",
      );
      return;
    }

    canvas.toBlob(
      (blob) => {
        if (!blob) {
          setError("The photo could not be saved. Try again.");
          return;
        }
        stop();
        onCapture(new File([blob], "camera-capture.jpg", { type: "image/jpeg" }));
      },
      "image/jpeg",
      0.95,
    );
  }

  return (
    <section className="space-y-3 rounded-card border border-line bg-surface p-3">
      <div className="relative overflow-hidden rounded-lg bg-surface-sunken">
        <video
          ref={videoRef}
          playsInline
          muted
          autoPlay
          // Mirrored for natural self-view only. The capture is not mirrored.
          className="block w-full -scale-x-100"
        />

        {/* Framing guide: filling this oval is what keeps the face large enough in
            frame for the resolution signal to stay high. */}
        <svg
          viewBox="0 0 100 100"
          preserveAspectRatio="none"
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 h-full w-full"
        >
          <ellipse
            cx="50"
            cy="48"
            rx="27"
            ry="38"
            fill="none"
            stroke="currentColor"
            strokeWidth="0.4"
            strokeDasharray="2 2"
            className="text-white/70"
            vectorEffect="non-scaling-stroke"
          />
        </svg>
      </div>

      <p className="text-xs leading-relaxed text-ink-subtle">
        Fill the oval with the face, square to the camera, in even light. Laptop
        webcams are lower resolution than a tablet&apos;s rear camera — the report will
        show reduced confidence if detail is limited.
      </p>

      {devices.length > 1 ? (
        <div className="space-y-1.5">
          <label htmlFor="camera-device" className="block text-sm font-medium text-ink">
            Camera
          </label>
          <select
            id="camera-device"
            value={deviceId ?? devices[0]?.deviceId ?? ""}
            onChange={(event) => setDeviceId(event.target.value)}
            className="touch-target w-full rounded-lg border border-line bg-surface px-3 py-2 text-sm text-ink outline-none focus:border-accent"
          >
            {devices.map((device) => (
              <option key={device.deviceId} value={device.deviceId}>
                {device.label}
              </option>
            ))}
          </select>
        </div>
      ) : null}

      {error ? (
        <p
          role="alert"
          className="rounded-card border border-notice-line bg-notice p-3 text-sm text-notice-ink"
        >
          {error}
        </p>
      ) : null}

      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          onClick={capture}
          disabled={!isReady}
          className="touch-target rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-accent-hover disabled:opacity-50"
        >
          {isReady ? "Take photo" : "Starting camera…"}
        </button>
        <button
          type="button"
          onClick={() => {
            stop();
            onCancel();
          }}
          className="touch-target rounded-lg border border-line px-4 py-2 text-sm text-ink"
        >
          Cancel
        </button>
      </div>
    </section>
  );
}
