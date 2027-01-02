"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import StaffPanel from "@/components/tournaments/StaffPanel";
import {
  errorClass,
  headingClass,
  mutedClass,
  panelClass,
} from "@/components/tournaments/ui";
import { useStaffToken } from "@/lib/auth";
import {
  ApiError,
  FORMAT_LABEL,
  LeaderboardEntry,
  TournamentDetail,
  TournamentMatch,
  errorText,
  fetchTournament,
} from "@/lib/tournaments";

const POLL_MS = 5000;

function MatchCard({ match, staff }: { match: TournamentMatch; staff: boolean }) {
  const [whitePoints, blackPoints] =
    match.result === "1/2-1/2" ? ["½", "½"] : (match.result?.split("-") ?? ["", ""]);
  const rows = [
    { side: "White", name: match.white_name, points: whitePoints },
    { side: "Black", name: match.black_name, points: blackPoints },
  ];

  return (
    <li className={panelClass}>
      <div className="flex items-center justify-between text-xs text-slate-600 dark:text-slate-400">
        <span>Board {match.board_number}</span>
        <span
          className={
            match.status === "LIVE"
              ? "font-semibold text-emerald-700 dark:text-emerald-400"
              : ""
          }
        >
          {match.status === "PENDING" ? "Waiting for players" : match.status.toLowerCase()}
        </span>
      </div>
      {rows.map((row) => (
        <div
          key={row.side}
          className={`mt-2 flex items-center justify-between gap-2 text-sm text-slate-900 dark:text-slate-100 ${
            row.points === "1" ? "font-semibold" : ""
          }`}
        >
          <span className="min-w-0 truncate">
            <span
              role="img"
              aria-label={row.side}
              className={`mr-2 inline-block size-2.5 rounded-full border border-slate-500 ${
                row.side === "White" ? "bg-white" : "bg-slate-950"
              }`}
            />
            {row.name ?? "To be decided"}
          </span>
          <span className="font-mono">{row.points}</span>
        </div>
      ))}
      <div className="mt-3 flex gap-4 text-sm text-slate-700 dark:text-slate-300">
        <Link href={`/match/${match.id}`} className="underline">
          View board
        </Link>
        {staff && match.status === "LIVE" && (
          <Link href={`/clock/${match.id}`} className="underline">
            Open clock
          </Link>
        )}
      </div>
    </li>
  );
}

function Leaderboard({ rows }: { rows: LeaderboardEntry[] }) {
  return (
    <section className={`overflow-x-auto ${panelClass}`}>
      <h2 className={headingClass}>Standings</h2>
      {rows.length === 0 ? (
        <p className={`mt-3 ${mutedClass}`}>No players checked in yet.</p>
      ) : (
        <table className="mt-3 w-full text-left text-sm text-slate-900 tabular-nums dark:text-slate-100">
          <thead className="text-xs text-slate-600 dark:text-slate-400">
            <tr>
              <th scope="col" className="py-1 pr-2 font-medium">#</th>
              <th scope="col" className="py-1 pr-2 font-medium">Player</th>
              <th scope="col" className="px-2 py-1 text-right font-medium">W</th>
              <th scope="col" className="px-2 py-1 text-right font-medium">D</th>
              <th scope="col" className="px-2 py-1 text-right font-medium">L</th>
              <th scope="col" className="py-1 pl-2 text-right font-medium">Points</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr
                key={row.participant_id}
                className="border-t border-slate-100 dark:border-slate-800"
              >
                <td className="py-2 pr-2">{row.rank}</td>
                <td className="max-w-40 truncate py-2 pr-2">{row.display_name}</td>
                <td className="px-2 py-2 text-right">{row.wins}</td>
                <td className="px-2 py-2 text-right">{row.draws}</td>
                <td className="px-2 py-2 text-right">{row.losses}</td>
                <td className="py-2 pl-2 text-right font-semibold">{row.score}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

export default function TournamentView({ id }: { id: string }) {
  const token = useStaffToken();
  const [detail, setDetail] = useState<TournamentDetail | null>(null);
  const [error, setError] = useState<{ text: string; missing: boolean } | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  // Poll so standings and the bracket follow results without a refresh. Each
  // request starts only after the previous one ends, so replies stay in order.
  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;

    async function load() {
      try {
        const next = await fetchTournament(id, controller.signal);
        if (controller.signal.aborted) return;
        setDetail(next);
        setError(null);
      } catch (err) {
        if (controller.signal.aborted) return;
        const missing =
          err instanceof ApiError && (err.status === 404 || err.status === 422);
        setError({
          text: missing ? "This tournament does not exist." : errorText(err),
          missing,
        });
        if (missing) return;
      }
      timer = setTimeout(load, POLL_MS);
    }

    void load();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [id, reloadKey]);

  const rounds = new Map<number, TournamentMatch[]>();
  for (const match of detail?.matches ?? []) {
    rounds.set(match.round_number, [...(rounds.get(match.round_number) ?? []), match]);
  }

  function roundTitle(round: number): string {
    if (detail?.tournament.format !== "KNOCKOUT") return `Round ${round}`;
    return round === rounds.size ? "Final" : "Semi-finals";
  }

  return (
    <main className="mx-auto w-full max-w-5xl px-4 py-8 sm:px-6">
      <Link href="/tournaments" className={`${mutedClass} font-medium`}>
        ← Tournaments
      </Link>

      {error && (
        <p role="alert" className={`mt-4 ${errorClass}`}>
          {error.text}
          {detail && !error.missing && " Showing the last known standings."}
        </p>
      )}
      {!detail && !error && (
        <p className={`mt-4 ${mutedClass}`}>Loading tournament...</p>
      )}

      {detail && (
        <>
          <h1 className="mt-4 text-2xl font-bold break-words text-slate-900 dark:text-slate-100">
            {detail.tournament.name}
          </h1>
          <p className={`mt-1 ${mutedClass}`}>
            {FORMAT_LABEL[detail.tournament.format]} ·{" "}
            {detail.tournament.status.toLowerCase()}
          </p>

          {token && detail.matches.length === 0 && (
            <StaffPanel
              token={token}
              detail={detail}
              onChanged={() => setReloadKey((k) => k + 1)}
            />
          )}

          <div className="mt-6 grid items-start gap-6 lg:grid-cols-[1fr_22rem]">
            <section className="min-w-0">
              {rounds.size === 0 ? (
                <p className={mutedClass}>Pairings have not been drawn yet.</p>
              ) : (
                [...rounds].map(([round, matches]) => (
                  <div key={round} className="mb-6">
                    <h2 className={headingClass}>{roundTitle(round)}</h2>
                    <ul className="mt-2 grid gap-3 sm:grid-cols-2">
                      {matches.map((match) => (
                        <MatchCard key={match.id} match={match} staff={token !== null} />
                      ))}
                    </ul>
                  </div>
                ))
              )}
            </section>
            <Leaderboard rows={detail.leaderboard} />
          </div>
        </>
      )}
    </main>
  );
}
