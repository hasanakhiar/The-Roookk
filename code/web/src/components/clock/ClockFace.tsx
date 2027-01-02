"use client";

import { ReactNode, useEffect, useState } from "react";

import {
  ClockState,
  Side,
  flaggedSide,
  formatClock,
  remainingMs,
} from "@/lib/clock";

interface ClockFaceProps {
  clock: ClockState;
  onTap: (side: Side) => void;
  disabled?: boolean;
  names?: { white: string | null; black: string | null };
  /** Control strip; receives the side whose time ran out, if any. */
  controls: (flagged: Side | null) => ReactNode;
}

/** Shared two-player face: Black's half on top (rotated), controls, White's half. */
export default function ClockFace({
  clock,
  onTap,
  disabled = false,
  names,
  controls,
}: ClockFaceProps) {
  const [tick, setTick] = useState(clock.updatedAt);

  useEffect(() => {
    if (!clock.running) return;
    const timer = setInterval(() => setTick(Date.now()), 100);
    return () => clearInterval(timer);
  }, [clock.running]);

  // Right after a tap `tick` can be older than the new clock state.
  const now = Math.max(tick, clock.updatedAt);
  const flagged = flaggedSide(clock, now);

  function renderHalf(side: Side) {
    const isBlack = side === "BLACK";
    const active = clock.running === side;
    const ms = remainingMs(clock, side, now);
    const label = (isBlack ? names?.black : names?.white) ?? (isBlack ? "Black" : "White");

    const colors =
      flagged === side
        ? "bg-red-700 text-white"
        : active
          ? "bg-emerald-600 text-white"
          : isBlack
            ? "bg-slate-900 text-slate-400"
            : "bg-slate-100 text-slate-600";

    const hint =
      flagged === side
        ? "Time out"
        : active
          ? "Tap when you have moved"
          : clock.running || clock.paused || disabled || flagged
            ? ""
            : `Tap to start ${isBlack ? "White" : "Black"}'s clock`;

    return (
      <button
        type="button"
        data-side={side}
        data-active={active}
        aria-label={`${label} clock, ${formatClock(ms)}`}
        aria-disabled={disabled}
        // pointerdown (not click) so a press registers instantly, even while
        // the other player's finger is still on the glass.
        onPointerDown={(e) => {
          if (e.button === 0 && !disabled) onTap(side);
        }}
        onKeyDown={(e) => {
          if (disabled || e.repeat || (e.key !== "Enter" && e.key !== " ")) return;
          e.preventDefault();
          onTap(side);
        }}
        onContextMenu={(e) => e.preventDefault()}
        className={`flex min-h-0 w-full touch-none flex-col items-center justify-center gap-2 overflow-hidden px-4 outline-none focus-visible:ring-4 focus-visible:ring-inset focus-visible:ring-sky-400 ${colors} ${
          isBlack ? "rotate-180" : ""
        }`}
      >
        <span className="max-w-full truncate text-lg font-medium">{label}</span>
        <span className="font-mono text-[min(26vw,20dvh)] font-bold leading-none tabular-nums">
          {formatClock(ms)}
        </span>
        <span className="h-5 text-sm">{hint}</span>
      </button>
    );
  }

  return (
    <main className="grid h-dvh touch-manipulation select-none grid-rows-[minmax(0,1fr)_auto_minmax(0,1fr)] overflow-hidden overscroll-none bg-slate-950 [-webkit-touch-callout:none]">
      {renderHalf("BLACK")}
      <div className="flex min-h-16 flex-wrap items-center justify-center gap-2 px-3 py-2 text-sm text-slate-200">
        {controls(flagged)}
      </div>
      {renderHalf("WHITE")}
    </main>
  );
}
