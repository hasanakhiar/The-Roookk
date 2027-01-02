"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { MatchState, WS_URL } from "@/lib/api";
import type { ClockState, Side } from "@/lib/clock";

const RECONNECT_MS = 2000;

export type LinkStatus = "connecting" | "live" | "reconnecting" | "not-found";

interface ServerClock {
  white_clock_ms: number;
  black_clock_ms: number;
  clock_running_side?: Side | null;
}

/** Server-authoritative clock for one match over /ws/match/{id}. */
export function useMatchClock(matchId: string, token: string) {
  const [clock, setClock] = useState<ClockState | null>(null);
  const [match, setMatch] = useState<Pick<
    MatchState,
    "status" | "result" | "white_name" | "black_name"
  > | null>(null);
  const [link, setLink] = useState<LinkStatus>("connecting");
  const [error, setError] = useState<string | null>(null);

  const wsRef = useRef<WebSocket | null>(null);
  // One tap in flight at a time: a double press must not reach the server twice.
  const pendingRef = useRef(false);

  useEffect(() => {
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;

    // Values are "correct as of arrival"; the face counts down from there.
    function applyClock(p: ServerClock) {
      setClock((prev) => ({
        whiteMs: p.white_clock_ms,
        blackMs: p.black_clock_ms,
        running:
          p.clock_running_side === undefined
            ? (prev?.running ?? null)
            : p.clock_running_side,
        paused: null,
        updatedAt: Date.now(),
      }));
    }

    function connect() {
      const ws = new WebSocket(`${WS_URL}/ws/match/${encodeURIComponent(matchId)}`);
      wsRef.current = ws;

      ws.onmessage = (event) => {
        if (stopped) return;
        let message: { type?: string; payload?: unknown };
        try {
          message = JSON.parse(String(event.data));
        } catch {
          return;
        }
        if (!message.payload) return;

        switch (message.type) {
          case "match_state": {
            const p = message.payload as MatchState;
            pendingRef.current = false;
            applyClock(p);
            setMatch(p);
            setLink("live");
            setError(null);
            break;
          }
          case "clock_sync":
            pendingRef.current = false;
            applyClock(message.payload as ServerClock);
            setError(null);
            break;
          case "move_applied": {
            const p = message.payload as ServerClock &
              Pick<MatchState, "status" | "result">;
            applyClock(p);
            setMatch((prev) =>
              prev ? { ...prev, status: p.status, result: p.result } : prev
            );
            break;
          }
          case "move_error":
            pendingRef.current = false;
            setError(
              (message.payload as { message?: string }).message ?? "Tap rejected"
            );
            break;
        }
      };

      ws.onclose = (event) => {
        if (stopped) return;
        pendingRef.current = false;
        if (event.code === 4404) {
          setLink("not-found");
          return;
        }
        setLink("reconnecting");
        timer = setTimeout(connect, RECONNECT_MS);
      };
    }

    connect();
    return () => {
      stopped = true;
      clearTimeout(timer);
      wsRef.current?.close();
      wsRef.current = null;
    };
  }, [matchId]);

  const tap = useCallback(
    (side: Side) => {
      const ws = wsRef.current;
      if (pendingRef.current || ws?.readyState !== WebSocket.OPEN) return;
      pendingRef.current = true;
      ws.send(JSON.stringify({ type: "clock_tap", payload: { side, token } }));
    },
    [token]
  );

  return { clock, match, link, error, tap };
}
