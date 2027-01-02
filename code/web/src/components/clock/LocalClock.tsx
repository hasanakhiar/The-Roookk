"use client";

import { useState } from "react";

import ClockFace from "@/components/clock/ClockFace";
import { PRESETS_MIN, newClock, tapClock, togglePause } from "@/lib/clock";

const buttonClass =
  "min-h-11 min-w-11 rounded-md px-3 font-medium disabled:opacity-40";

/** Standalone two-player clock. Needs no backend. */
export default function LocalClock() {
  const [minutes, setMinutes] = useState<number>(10);
  const [clock, setClock] = useState(() => newClock(10));

  function reset(nextMinutes: number) {
    setMinutes(nextMinutes);
    setClock(newClock(nextMinutes));
  }

  return (
    <ClockFace
      clock={clock}
      onTap={(side) => {
        const now = Date.now();
        setClock((c) => tapClock(c, side, now));
      }}
      controls={(flagged) => {
        // Presets and Reset are locked while a clock runs so a stray palm
        // between the two halves cannot wipe a game: pause first.
        const locked = clock.running !== null && !flagged;
        return (
          <>
            {PRESETS_MIN.map((m) => (
              <button
                key={m}
                type="button"
                disabled={locked}
                aria-pressed={minutes === m}
                onClick={() => reset(m)}
                className={`${buttonClass} ${
                  minutes === m ? "bg-slate-100 text-slate-900" : "bg-slate-800"
                }`}
              >
                {m}+0
              </button>
            ))}
            <button
              type="button"
              disabled={flagged !== null || (!clock.running && !clock.paused)}
              onClick={() => {
                const now = Date.now();
                setClock((c) => togglePause(c, now));
              }}
              className={`${buttonClass} bg-amber-400 text-slate-950`}
            >
              {clock.paused ? "Resume" : "Pause"}
            </button>
            <button
              type="button"
              disabled={locked}
              onClick={() => reset(minutes)}
              className={`${buttonClass} bg-slate-800`}
            >
              Reset
            </button>
          </>
        );
      }}
    />
  );
}
