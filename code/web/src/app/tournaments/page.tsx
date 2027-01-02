import type { Metadata } from "next";

import TournamentList from "@/components/tournaments/TournamentList";

export const metadata: Metadata = { title: "Tournaments — The Roook" };

export default function TournamentsPage() {
  return <TournamentList />;
}
