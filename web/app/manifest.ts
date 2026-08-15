import type { MetadataRoute } from "next";

/**
 * PWA manifest, so the app installs to the home screen of the clinic's iPads and
 * Android tablets and runs without browser chrome. This is what makes a LAN-hosted
 * deployment feel like an app without any cloud spend or app-store process.
 */
export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "SkinSense AI",
    short_name: "SkinSense",
    description:
      "Cosmetic skin-appearance analysis for aesthetic clinics. Not a medical device and not a diagnostic tool.",
    start_url: "/patients",
    display: "standalone",
    orientation: "portrait",
    background_color: "#fbfbfd",
    theme_color: "#fbfbfd",
    icons: [
      // Placeholder: replace with real 192px and 512px PNGs before installing on
      // clinic devices. Referencing files that do not exist yet would make the
      // manifest fail to install, so only the maskable-safe sizes are listed.
    ],
  };
}
