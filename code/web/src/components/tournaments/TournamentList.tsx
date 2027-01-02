"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";

import {
  buttonClass,
  errorClass,
  headingClass,
  inputClass,
  mutedClass,
  panelClass,
} from "@/components/tournaments/ui";
import { useStaffToken } from "@/lib/auth";
import {
  FORMAT_LABEL,
  Tournament,
  TournamentFormat,
  createTournament,
  errorText,
  listTournaments,
} from "@/lib/tournaments";

function CreateForm({ token }: { token: string }) {
  const router = useRouter();
  const [name, setName] = useState("");
  const [format, setFormat] = useState<TournamentFormat>("KNOCKOUT");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const created = await createTournament(token, { name, format });
      router.push(`/tournaments/${created.id}`);
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} className={`mt-6 ${panelClass}`}>
      <h2 className={headingClass}>New tournament</h2>
      <div className="mt-3 flex flex-col gap-3 sm:flex-row">
        <input
          aria-label="Tournament name"
          required
          maxLength={128}
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="Tournament name"
          className={`flex-1 ${inputClass}`}
        />
        <select
          aria-label="Format"
          value={format}
          onChange={(e) => setFormat(e.target.value as TournamentFormat)}
          className={inputClass}
        >
          {Object.entries(FORMAT_LABEL).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
        <button type="submit" disabled={busy || !name.trim()} className={buttonClass}>
          Create
        </button>
      </div>
      {error && (
        <p role="alert" className={`mt-3 ${errorClass}`}>
          {error}
        </p>
      )}
    </form>
  );
}

export default function TournamentList() {
  const token = useStaffToken();
  const [tournaments, setTournaments] = useState<Tournament[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    listTournaments(controller.signal)
      .then(setTournaments)
      .catch((err: unknown) => {
        if (!controller.signal.aborted) setError(errorText(err));
      });
    return () => controller.abort();
  }, []);

  return (
    <main className="mx-auto w-full max-w-3xl px-4 py-8 sm:px-6">
      <Link href="/" className={`${mutedClass} font-medium`}>
        ← The Roook
      </Link>
      <h1 className="mt-4 text-2xl font-bold text-slate-900 dark:text-slate-100">
        Tournaments
      </h1>

      {token && <CreateForm token={token} />}

      {error ? (
        <p role="alert" className={`mt-6 ${errorClass}`}>
          {error}
        </p>
      ) : !tournaments ? (
        <p className={`mt-6 ${mutedClass}`}>Loading tournaments...</p>
      ) : tournaments.length === 0 ? (
        <p className={`mt-6 ${mutedClass}`}>No tournaments yet.</p>
      ) : (
        <ul className="mt-6 space-y-2">
          {tournaments.map((t) => (
            <li key={t.id}>
              <Link
                href={`/tournaments/${t.id}`}
                className={`flex items-center justify-between gap-4 hover:border-slate-400 dark:hover:border-slate-600 ${panelClass}`}
              >
                <span className="min-w-0 truncate font-medium text-slate-900 dark:text-slate-100">
                  {t.name}
                </span>
                <span className={`shrink-0 ${mutedClass}`}>
                  {FORMAT_LABEL[t.format]} · {t.status.toLowerCase()}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </main>
  );
}
