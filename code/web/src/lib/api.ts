export const API_URL =
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export const WS_URL =
  process.env.NEXT_PUBLIC_WS_URL ?? "ws://localhost:8000";

export interface MoveEvent {
  id: string;
  ply: number;
  san: string;
  uci: string;
  fen_after: string;
  source: "CV" | "MANUAL_FIX";
  white_clock_ms: number;
  black_clock_ms: number;
  created_at: string;
}

export interface MatchState {
  id: string;
  status: "PENDING" | "LIVE" | "FINISHED";
  result: string | null;
  fen: string;
  pgn: string;
  moves: MoveEvent[];
  white_clock_ms: number;
  black_clock_ms: number;
  clock_running_side: "WHITE" | "BLACK" | null;
  white_name: string | null;
  black_name: string | null;
}

export async function fetchMatch(matchId: string): Promise<MatchState> {
  const res = await fetch(`${API_URL}/api/matches/${encodeURIComponent(matchId)}`, {
    cache: "no-store",
  });
  if (!res.ok) {
    throw new Error(`Failed to fetch match ${matchId}: ${res.status}`);
  }
  return res.json() as Promise<MatchState>;
}
