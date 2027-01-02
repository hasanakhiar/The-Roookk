"use client";

import { FormEvent, useState } from "react";

export default function PairingScreen({
  onPair,
  onSkip,
}: {
  onPair: (pin: string) => void;
  onSkip: () => void;
}) {
  const [pin, setPin] = useState("");

  function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (/^\d{6}$/.test(pin)) onPair(pin);
  }

  return (
    <main className="flex h-dvh touch-manipulation flex-col items-center justify-center gap-6 overflow-hidden bg-slate-950 px-6 text-slate-100">
      <div className="text-center">
        <h1 className="text-2xl font-bold">Pair this clock</h1>
        <p className="mt-2 text-sm text-slate-400">
          Enter the 6-digit clock PIN from the tournament organiser.
        </p>
      </div>
      <form onSubmit={handleSubmit} className="flex w-full max-w-xs flex-col gap-3">
        <input
          aria-label="6-digit clock PIN"
          inputMode="numeric"
          autoComplete="one-time-code"
          maxLength={6}
          value={pin}
          onChange={(e) => setPin(e.target.value.replace(/\D/g, ""))}
          placeholder="000000"
          className="rounded-md border border-slate-700 bg-slate-900 px-4 py-3 text-center font-mono text-3xl tracking-[0.3em] placeholder-slate-700 focus:border-emerald-500 focus:outline-none"
        />
        <button
          type="submit"
          disabled={pin.length !== 6}
          className="min-h-12 rounded-md bg-emerald-600 font-semibold disabled:opacity-40"
        >
          Pair clock
        </button>
      </form>
      <button
        type="button"
        onClick={onSkip}
        className="min-h-11 text-sm text-slate-400 underline"
      >
        Use as a standalone clock instead
      </button>
    </main>
  );
}
