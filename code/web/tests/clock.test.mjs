// Run with `npm test` (Node >= 22.18 strips the TypeScript types natively).
import assert from "node:assert/strict";
import test from "node:test";

import {
  flaggedSide,
  formatClock,
  newClock,
  remainingMs,
  tapClock,
  togglePause,
} from "../src/lib/clock.ts";

test("the first tap starts the opponent's clock", () => {
  const c = tapClock(newClock(5), "BLACK", 1_000);
  assert.equal(c.running, "WHITE");
  assert.equal(remainingMs(c, "WHITE", 4_000), 297_000);
  assert.equal(remainingMs(c, "BLACK", 4_000), 300_000);
});

test("only the running side can press", () => {
  const c = tapClock(newClock(5), "BLACK", 0);
  assert.equal(tapClock(c, "BLACK", 1_000), c);
  const next = tapClock(c, "WHITE", 10_000);
  assert.equal(next.running, "BLACK");
  assert.equal(next.whiteMs, 290_000);
});

test("pause freezes both clocks and resume continues the same side", () => {
  let c = tapClock(newClock(5), "BLACK", 0);
  c = togglePause(c, 10_000);
  assert.equal(remainingMs(c, "WHITE", 99_000), 290_000);
  assert.equal(tapClock(c, "WHITE", 99_000), c);
  c = togglePause(c, 100_000);
  assert.equal(c.running, "WHITE");
  assert.equal(remainingMs(c, "WHITE", 101_000), 289_000);
});

test("pause does nothing before the game starts", () => {
  const c = newClock(5);
  assert.equal(togglePause(c, 1_000), c);
});

test("a flagged clock stops at zero and ignores input", () => {
  const c = tapClock(newClock(5), "BLACK", 0);
  const late = 400_000;
  assert.equal(remainingMs(c, "WHITE", late), 0);
  assert.equal(flaggedSide(c, late), "WHITE");
  assert.equal(tapClock(c, "WHITE", late), c);
  assert.equal(togglePause(c, late), c);
});

test("many fast taps never create or lose time", () => {
  let c = tapClock(newClock(5), "BLACK", 0);
  for (let t = 7; t <= 70_000; t += 7) c = tapClock(c, c.running, t);
  assert.equal(c.whiteMs + c.blackMs, 600_000 - 70_000);
});

test("formatClock", () => {
  assert.equal(formatClock(600_000), "10:00");
  assert.equal(formatClock(59_999), "00:59");
  assert.equal(formatClock(-5), "00:00");
});
