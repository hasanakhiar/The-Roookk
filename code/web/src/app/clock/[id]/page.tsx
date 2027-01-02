import type { Metadata, Viewport } from "next";

import LocalClock from "@/components/clock/LocalClock";

export const metadata: Metadata = { title: "Tabletop Clock — The Roook" };

// Two players hammer this screen, so pinch and double-tap zoom are disabled here only.
export const viewport: Viewport = {
  maximumScale: 1,
  userScalable: false,
  viewportFit: "cover",
};

export default function ClockPage() {
  return <LocalClock />;
}
