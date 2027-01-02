import type { Metadata, Viewport } from "next";
import { Suspense } from "react";

import ClockScreen from "@/components/clock/ClockScreen";

export const metadata: Metadata = { title: "Tabletop Clock — The Roook" };

// Two players hammer this screen, so pinch and double-tap zoom are disabled here only.
export const viewport: Viewport = {
  maximumScale: 1,
  userScalable: false,
  viewportFit: "cover",
};

export default function ClockPage({ params }: PageProps<"/clock/[id]">) {
  return (
    <Suspense fallback={<div className="h-dvh bg-slate-950" />}>
      {params.then(({ id }) => (
        <ClockScreen key={id} id={id} />
      ))}
    </Suspense>
  );
}
