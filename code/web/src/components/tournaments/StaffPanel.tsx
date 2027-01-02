"use client";

import { FormEvent, useState } from "react";

import {
  buttonClass,
  errorClass,
  headingClass,
  inputClass,
  mutedClass,
  panelClass,
} from "@/components/tournaments/ui";
import {
  PLAYERS_PER_TOURNAMENT,
  TournamentDetail,
  addParticipant,
  errorText,
  generatePairings,
} from "@/lib/tournaments";

/** Staff-only check-in and pairing controls, shown until pairings exist. */
export default function StaffPanel({
  token,
  detail,
  onChanged,
}: {
  token: string;
  detail: TournamentDetail;
  onChanged: () => void;
}) {
  const [name, setName] = useState("");
  const [rosterId, setRosterId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const id = detail.tournament.id;
  const missing = PLAYERS_PER_TOURNAMENT - detail.participants.length;

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await action();
      onChanged();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  function handleAdd(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    void run(async () => {
      await addParticipant(token, id, {
        display_name: name,
        roster_id: rosterId.trim() || null,
      });
      setName("");
      setRosterId("");
    });
  }

  return (
    <section className={`mt-6 ${panelClass}`}>
      <h2 className={headingClass}>Staff: check-in</h2>
      {missing > 0 ? (
        <form onSubmit={handleAdd} className="mt-3 flex flex-col gap-3 sm:flex-row">
          <input
            aria-label="Player name"
            required
            maxLength={128}
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Player name"
            className={`flex-1 ${inputClass}`}
          />
          <input
            aria-label="Student or club ID (optional)"
            maxLength={64}
            value={rosterId}
            onChange={(e) => setRosterId(e.target.value)}
            placeholder="ID (optional)"
            className={inputClass}
          />
          <button type="submit" disabled={busy || !name.trim()} className={buttonClass}>
            Add player
          </button>
        </form>
      ) : (
        <button
          type="button"
          disabled={busy}
          onClick={() => void run(() => generatePairings(token, id))}
          className={`mt-3 ${buttonClass}`}
        >
          Generate Pairings
        </button>
      )}
      <p className={`mt-3 ${mutedClass}`}>
        {missing > 0
          ? `${missing} more ${missing === 1 ? "player" : "players"} needed before pairings can be drawn.`
          : "All players are in. Positions are drawn at random and cannot be redrawn."}
      </p>
      {error && (
        <p role="alert" className={`mt-3 ${errorClass}`}>
          {error}
        </p>
      )}
    </section>
  );
}
