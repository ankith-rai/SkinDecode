import type { Metadata, Viewport } from "next";

import "./globals.css";

export const metadata: Metadata = {
  title: "SkinSense AI",
  description:
    "Cosmetic skin-appearance analysis for aesthetic clinics. Not a medical device and not a diagnostic tool.",
  // The app installs to clinic tablets as a PWA; this is the home-screen name.
  applicationName: "SkinSense AI",
  robots: { index: false, follow: false },
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  // Locked to prevent the pinch-zoom that a mounted clinic tablet triggers by accident.
  maximumScale: 1,
  userScalable: false,
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-dvh antialiased">{children}</body>
    </html>
  );
}
