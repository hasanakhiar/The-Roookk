export type Side = "WHITE" | "BLACK";

/**
 * Clock values are stored as "ms left at `updatedAt`" instead of being
 * decremented by a timer. Remaining time is always derived from the wall clock,
 * so slow renders, throttled tabs and a sleeping phone cannot cause drift.
 */
export interface ClockState {
  whiteMs: number;
  blackMs: number;
  running: Side | null;
  /** Side to resume after a pause; null when not paused. */
  paused: Side | null;
  updatedAt: number;
}

export const PRESETS_MIN = [5, 10, 15] as const;

export function otherSide(side: Side): Side {
  return side === "WHITE" ? "BLACK" : "WHITE";
}

export function newClock(minutes: number): ClockState {
  const ms = minutes * 60_000;
  return { whiteMs: ms, blackMs: ms, running: null, paused: null, updatedAt: 0 };
}

export function remainingMs(clock: ClockState, side: Side, now: number): number {
  const stored = side === "WHITE" ? clock.whiteMs : clock.blackMs;
  const elapsed =
    clock.running === side ? Math.max(0, now - clock.updatedAt) : 0;
  return Math.max(0, stored - elapsed);
}

export function flaggedSide(clock: ClockState, now: number): Side | null {
  if (remainingMs(clock, "WHITE", now) === 0) return "WHITE";
  if (remainingMs(clock, "BLACK", now) === 0) return "BLACK";
  return null;
}

function settle(clock: ClockState, now: number): ClockState {
  return {
    ...clock,
    whiteMs: remainingMs(clock, "WHITE", now),
    blackMs: remainingMs(clock, "BLACK", now),
    updatedAt: now,
  };
}

/** `side` presses their half: their clock stops and the opponent's starts. */
export function tapClock(clock: ClockState, side: Side, now: number): ClockState {
  if (clock.paused || flaggedSide(clock, now)) return clock;
  if (clock.running !== null && clock.running !== side) return clock;
  return { ...settle(clock, now), running: otherSide(side) };
}

export function togglePause(clock: ClockState, now: number): ClockState {
  if (clock.paused) {
    return { ...clock, running: clock.paused, paused: null, updatedAt: now };
  }
  if (!clock.running || flaggedSide(clock, now)) return clock;
  return { ...settle(clock, now), running: null, paused: clock.running };
}

export function formatClock(ms: number): string {
  const totalSeconds = Math.max(0, Math.floor(ms / 1000));
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
}
