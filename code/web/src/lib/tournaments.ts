import { API_URL, MatchState } from "@/lib/api";

export type TournamentFormat = "KNOCKOUT" | "ROUND_ROBIN";

export const FORMAT_LABEL: Record<TournamentFormat, string> = {
  KNOCKOUT: "Knockout",
  ROUND_ROBIN: "Round robin",
};

/** The API pairs exactly four players for now. */
export const PLAYERS_PER_TOURNAMENT = 4;

export interface Tournament {
  id: string;
  name: string;
  format: TournamentFormat;
  status: "DRAFT" | "ACTIVE" | "COMPLETED";
  created_at: string;
}

export interface Participant {
  id: string;
  display_name: string;
}

export interface TournamentMatch {
  id: string;
  round_number: number;
  board_number: number;
  status: MatchState["status"];
  result: string | null;
  white_participant_id: string | null;
  black_participant_id: string | null;
  white_name: string | null;
  black_name: string | null;
  next_match_id: string | null;
}

export interface LeaderboardEntry {
  rank: number;
  participant_id: string;
  display_name: string;
  played: number;
  wins: number;
  draws: number;
  losses: number;
  score: number;
}

export interface TournamentDetail {
  tournament: Tournament;
  participants: Participant[];
  matches: TournamentMatch[];
  leaderboard: LeaderboardEntry[];
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string
  ) {
    super(message);
  }
}

export function errorText(err: unknown): string {
  return err instanceof ApiError ? err.message : "Cannot reach the server.";
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_URL}/api/tournaments${path}`, {
    cache: "no-store",
    ...init,
  });
  if (res.ok) return res.json() as Promise<T>;

  const body = await res.json().catch(() => null);
  // FastAPI sends a string for our own errors and a list for validation errors.
  const detail = Array.isArray(body?.detail) ? body.detail[0]?.msg : body?.detail;
  throw new ApiError(
    res.status,
    res.status === 401
      ? "Your staff login has expired. Please log in again."
      : (detail ?? `Request failed (${res.status})`)
  );
}

function post<T>(path: string, token: string, body?: unknown): Promise<T> {
  return request<T>(path, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

export const listTournaments = (signal?: AbortSignal) =>
  request<Tournament[]>("", { signal });

export const fetchTournament = (id: string, signal?: AbortSignal) =>
  request<TournamentDetail>(`/${encodeURIComponent(id)}`, { signal });

export const createTournament = (
  token: string,
  body: { name: string; format: TournamentFormat }
) => post<Tournament>("", token, body);

export const addParticipant = (
  token: string,
  id: string,
  body: { display_name: string; roster_id: string | null }
) => post<Participant>(`/${encodeURIComponent(id)}/participants`, token, body);

export const generatePairings = (token: string, id: string) =>
  post<TournamentDetail>(`/${encodeURIComponent(id)}/generate-pairings`, token);
