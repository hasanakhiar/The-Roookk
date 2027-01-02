import type { Metadata } from "next";
import { Suspense } from "react";

import TournamentView from "@/components/tournaments/TournamentView";

export const metadata: Metadata = { title: "Tournament — The Roook" };

export default function TournamentPage({
  params,
}: PageProps<"/tournaments/[id]">) {
  return (
    <Suspense
      fallback={<p className="px-6 py-12 text-sm">Loading tournament...</p>}
    >
      {params.then(({ id }) => (
        <TournamentView key={id} id={id} />
      ))}
    </Suspense>
  );
}
