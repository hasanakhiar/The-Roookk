"use client";

import ClockFace from "@/components/clock/ClockFace";
import { flaggedSide } from "@/lib/clock";
import { useMatchClock } from "@/lib/useMatchClock";

/** Clock phone paired to a real match; the server owns the time. */
export default function LiveClock({
  matchId,
  token,
  onUnpair,
}: {
  matchId: string;
  token: string;
  onUnpair: () => void;
}) {
  const { clock, match, link, error, tap } = useMatchClock(matchId, token);

  const unpairButton = (
    <button
      type="button"
      onClick={onUnpair}
      className="min-h-11 rounded-md bg-slate-800 px-3 font-medium text-slate-200"
    >
      Unpair
    </button>
  );

  if (!clock || !match) {
    return (
      <main className="flex h-dvh flex-col items-center justify-center gap-4 bg-slate-950 px-6 text-center text-slate-200">
        <p role="status">
          {link === "not-found"
            ? "This match does not exist. Check the link with the organiser."
            : link === "reconnecting"
              ? "Cannot reach the match server. Retrying..."
              : "Connecting to the match..."}
        </p>
        {unpairButton}
      </main>
    );
  }

  const playable = link === "live" && match.status === "LIVE";

  const statusText =
    link !== "live"
      ? "Reconnecting..."
      : match.status === "FINISHED"
        ? `Game over ${match.result ?? ""}`
        : match.status === "PENDING"
          ? "Waiting for the match to start"
          : error;

  return (
    <ClockFace
      clock={clock}
      names={{ white: match.white_name, black: match.black_name }}
      disabled={!playable}
      onTap={(side) => {
        // The idle side pressing is harmless; don't bother the server with it.
        if (flaggedSide(clock, Date.now())) return;
        if (clock.running === null || clock.running === side) tap(side);
      }}
      controls={(flagged) => (
        <>
          <span role="status" className="px-2">
            {statusText ??
              (flagged ? "Time out: call the organiser" : "Live match clock")}
          </span>
          {/* Hidden mid-game so a stray palm cannot drop the pairing. */}
          {(clock.running === null || !playable) && unpairButton}
        </>
      )}
    />
  );
}
