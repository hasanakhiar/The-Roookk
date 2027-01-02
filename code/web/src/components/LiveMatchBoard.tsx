"use client";

import { Chess } from "chess.js";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Chessboard } from "react-chessboard";
import type { PieceDropHandlerArgs } from "react-chessboard";

import { MatchState, MoveEvent, WS_URL, fetchMatch } from "@/lib/api";

type WsStatus = "connecting" | "live" | "reconnecting" | "closed";

interface MoveAppliedPayload {
  id?: string;
  ply: number;
  san: string;
  uci: string;
  fen: string;
  pgn: string;
  source?: MoveEvent["source"];
  white_clock_ms: number;
  black_clock_ms: number;
  clock_running_side?: "WHITE" | "BLACK" | null;
  status: MatchState["status"];
  result: string | null;
  created_at?: string;
}

interface ClockSyncPayload {
  white_clock_ms: number;
  black_clock_ms: number;
  clock_running_side: "WHITE" | "BLACK" | null;
  server_ts: string;
}

function formatClock(ms: number): string {
  const totalSeconds = Math.max(0, Math.floor(ms / 1000));
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
}

export default function LiveMatchBoard({ matchId }: { matchId: string }) {
  const [match, setMatch] = useState<MatchState | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [moveError, setMoveError] = useState<string | null>(null);
  const [wsStatus, setWsStatus] = useState<WsStatus>("connecting");

  const wsRef = useRef<WebSocket | null>(null);
  const reconnectTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const stopReconnectRef = useRef(false);
  const fenRef = useRef<string | null>(null);

  useEffect(() => {
    fenRef.current = match?.fen ?? null;
  }, [match?.fen]);

  // Initial REST hydration (never overwrite newer live WS state)
  useEffect(() => {
    let cancelled = false;
    stopReconnectRef.current = false;

    fetchMatch(matchId)
      .then((data) => {
        if (!cancelled) {
          setMatch((prev) => prev ?? data);
          setLoadError(null);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          const message =
            err instanceof Error ? err.message : "Failed to load match";
          setLoadError(message);
          if (message.includes(": 404") || message.includes(": 422")) {
            stopReconnectRef.current = true;
            if (reconnectTimerRef.current) {
              clearTimeout(reconnectTimerRef.current);
              reconnectTimerRef.current = null;
            }
            if (wsRef.current) {
              wsRef.current.close();
              wsRef.current = null;
            }
            setWsStatus("closed");
          }
        }
      });

    return () => {
      cancelled = true;
    };
  }, [matchId]);

  // WebSocket lifecycle (StrictMode-safe cleanup)
  useEffect(() => {
    let unmounted = false;

    function connect(isReconnect: boolean) {
      if (unmounted || stopReconnectRef.current) return;
      setWsStatus(isReconnect ? "reconnecting" : "connecting");

      const ws = new WebSocket(
        `${WS_URL}/ws/match/${encodeURIComponent(matchId)}`
      );
      wsRef.current = ws;

      ws.onopen = () => {
        if (!unmounted && !stopReconnectRef.current) {
          setWsStatus("live");
        }
      };

      ws.onmessage = (event) => {
        if (unmounted) return;
        let parsed: { type?: string; payload?: unknown };
        try {
          parsed = JSON.parse(String(event.data));
        } catch {
          return;
        }

        const { type, payload } = parsed;
        if (type === "match_state" && payload) {
          setMatch(payload as MatchState);
          setLoadError(null);
          setMoveError(null);
        } else if (type === "move_applied" && payload) {
          const p = payload as MoveAppliedPayload;
          setMoveError(null);
          setMatch((prev) => {
            if (!prev) return prev;
            const alreadyPresent = prev.moves.some((m) => m.ply === p.ply);
            const nextMove: MoveEvent = {
              id: p.id ?? `ply-${p.ply}`,
              ply: p.ply,
              san: p.san,
              uci: p.uci,
              fen_after: p.fen,
              source: p.source ?? "MANUAL_FIX",
              white_clock_ms: p.white_clock_ms,
              black_clock_ms: p.black_clock_ms,
              created_at: p.created_at ?? new Date().toISOString(),
            };
            return {
              ...prev,
              fen: p.fen,
              pgn: p.pgn,
              white_clock_ms: p.white_clock_ms,
              black_clock_ms: p.black_clock_ms,
              clock_running_side:
                p.clock_running_side !== undefined
                  ? p.clock_running_side
                  : prev.clock_running_side,
              status: p.status,
              result: p.result,
              moves: alreadyPresent ? prev.moves : [...prev.moves, nextMove],
            };
          });
        } else if (type === "clock_sync" && payload) {
          const p = payload as ClockSyncPayload;
          setMatch((prev) =>
            prev
              ? {
                  ...prev,
                  white_clock_ms: p.white_clock_ms,
                  black_clock_ms: p.black_clock_ms,
                  clock_running_side: p.clock_running_side,
                }
              : prev
          );
        } else if (type === "move_error" && payload) {
          const p = payload as { message?: string };
          setMoveError(p.message ?? "Move rejected by server");
        }
      };

      ws.onclose = (event) => {
        if (wsRef.current === ws) {
          wsRef.current = null;
        }
        if (unmounted) return;
        if (event.code === 4404 || stopReconnectRef.current) {
          stopReconnectRef.current = true;
          setWsStatus("closed");
          setLoadError((prev) => prev ?? "Match not found");
          return;
        }
        setWsStatus("reconnecting");
        reconnectTimerRef.current = setTimeout(() => connect(true), 2000);
      };

      ws.onerror = () => {
        // onclose handles reconnect
      };
    }

    connect(false);

    return () => {
      unmounted = true;
      if (reconnectTimerRef.current) {
        clearTimeout(reconnectTimerRef.current);
        reconnectTimerRef.current = null;
      }
      if (wsRef.current) {
        wsRef.current.close();
        wsRef.current = null;
      }
    };
  }, [matchId]);

  // 1-second local display clock countdown for the running side
  const matchStatus = match?.status;
  const clockRunningSide = match?.clock_running_side;

  useEffect(() => {
    if (matchStatus !== "LIVE" || !clockRunningSide) {
      return;
    }
    const timer = setInterval(() => {
      setMatch((prev) => {
        if (
          !prev ||
          prev.status !== "LIVE" ||
          prev.clock_running_side !== clockRunningSide
        ) {
          return prev;
        }
        if (clockRunningSide === "WHITE") {
          return {
            ...prev,
            white_clock_ms: Math.max(0, prev.white_clock_ms - 1000),
          };
        }
        return {
          ...prev,
          black_clock_ms: Math.max(0, prev.black_clock_ms - 1000),
        };
      });
    }, 1000);

    return () => clearInterval(timer);
  }, [matchStatus, clockRunningSide]);

  const handlePieceDrop = useCallback(
    ({ sourceSquare, targetSquare }: PieceDropHandlerArgs): boolean => {
      if (!targetSquare) return false;
      const ws = wsRef.current;
      if (!ws || ws.readyState !== WebSocket.OPEN) {
        setMoveError("Disconnected — reconnecting to live match...");
        return false;
      }

      const currentFen = fenRef.current;
      if (!currentFen) return false;

      // Validate locally with chess.js so react-chessboard@5 never keeps stale
      // manuallyDroppedPieceAndSquare state on illegal drops.
      let promotion: string | undefined;
      try {
        const board = new Chess(currentFen);
        const piece = board.get(sourceSquare as Parameters<Chess["get"]>[0]);
        if (
          piece?.type === "p" &&
          (targetSquare.endsWith("8") || targetSquare.endsWith("1"))
        ) {
          promotion = "q";
        }
        const check = board.move({
          from: sourceSquare,
          to: targetSquare,
          promotion,
        });
        if (!check) {
          setMoveError("Illegal move");
          return false;
        }
      } catch {
        setMoveError("Illegal move");
        return false;
      }

      setMoveError(null);
      ws.send(
        JSON.stringify({
          type: "submit_move",
          payload: {
            from: sourceSquare,
            to: targetSquare,
            ...(promotion ? { promotion } : {}),
            source: "MANUAL_FIX",
            token: "",
          },
        })
      );
      return true;
    },
    []
  );

  const movePairs = useMemo(() => {
    if (!match) return [];
    const pairs: Array<{ moveNumber: number; white?: string; black?: string }> =
      [];
    for (let i = 0; i < match.moves.length; i += 2) {
      pairs.push({
        moveNumber: Math.floor(i / 2) + 1,
        white: match.moves[i]?.san,
        black: match.moves[i + 1]?.san,
      });
    }
    return pairs;
  }, [match]);

  const wsBadgeClass =
    wsStatus === "live"
      ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/40 dark:text-emerald-300"
      : wsStatus === "closed"
        ? "bg-red-100 text-red-800 dark:bg-red-900/40 dark:text-red-300"
        : "bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-300";

  const wsBadgeLabel =
    wsStatus === "live"
      ? "Live"
      : wsStatus === "reconnecting"
        ? "Reconnecting..."
        : wsStatus === "closed"
          ? "Disconnected"
          : "Connecting...";

  if (loadError && !match) {
    return (
      <main className="mx-auto flex min-h-screen max-w-2xl flex-col justify-center px-6 py-12">
        <h1 className="text-xl font-semibold text-slate-900 dark:text-slate-100">
          Unable to load match
        </h1>
        <p className="mt-2 text-sm text-red-600 dark:text-red-400">
          {loadError}
        </p>
        <Link
          href="/"
          className="mt-6 inline-block text-sm text-slate-700 underline hover:text-slate-900 dark:text-slate-300 dark:hover:text-white"
        >
          ← Back to Home
        </Link>
      </main>
    );
  }

  if (!match) {
    return (
      <main className="mx-auto flex min-h-screen max-w-2xl flex-col justify-center px-6 py-12">
        <p className="text-sm text-slate-600 dark:text-slate-400">
          Loading match...
        </p>
      </main>
    );
  }

  return (
    <main className="mx-auto min-h-screen max-w-5xl px-4 py-8 sm:px-6">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-4 dark:border-slate-800">
        <div className="flex items-center gap-3">
          <Link
            href="/"
            className="text-sm font-medium text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100"
          >
            ← The Roook
          </Link>
          <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-700 dark:bg-slate-800 dark:text-slate-300">
            {match.status}
          </span>
          {match.result && (
            <span className="rounded-full bg-slate-900 px-2.5 py-0.5 text-xs font-semibold text-white dark:bg-slate-100 dark:text-slate-900">
              {match.result}
            </span>
          )}
        </div>
        <span
          className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${wsBadgeClass}`}
        >
          {wsBadgeLabel}
        </span>
      </header>

      {moveError && (
        <div
          role="alert"
          className="mt-4 flex items-center justify-between gap-3 rounded-md border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-800 dark:border-red-800 dark:bg-red-950/50 dark:text-red-300"
        >
          <span>{moveError}</span>
          <button
            type="button"
            onClick={() => setMoveError(null)}
            className="text-xs font-semibold underline hover:opacity-80"
          >
            Dismiss
          </button>
        </div>
      )}

      <div className="mt-6 grid gap-6 lg:grid-cols-[minmax(0,520px)_1fr]">
        <section className="flex flex-col gap-3">
          <div className="flex items-center justify-between rounded-md border border-slate-200 bg-white px-4 py-2 dark:border-slate-800 dark:bg-slate-900">
            <span className="font-medium text-slate-900 dark:text-slate-100">
              {match.black_name ?? "Black"}
            </span>
            <span
              className={`font-mono text-lg font-semibold ${
                match.status === "LIVE" && match.clock_running_side === "BLACK"
                  ? "text-emerald-600 dark:text-emerald-400"
                  : "text-slate-700 dark:text-slate-300"
              }`}
            >
              {formatClock(match.black_clock_ms)}
            </span>
          </div>

          <div className="w-full max-w-[520px]">
            <Chessboard
              options={{
                id: matchId,
                position: match.fen,
                onPieceDrop: handlePieceDrop,
                allowDragging: match.status === "LIVE",
              }}
            />
          </div>

          <div className="flex items-center justify-between rounded-md border border-slate-200 bg-white px-4 py-2 dark:border-slate-800 dark:bg-slate-900">
            <span className="font-medium text-slate-900 dark:text-slate-100">
              {match.white_name ?? "White"}
            </span>
            <span
              className={`font-mono text-lg font-semibold ${
                match.status === "LIVE" && match.clock_running_side === "WHITE"
                  ? "text-emerald-600 dark:text-emerald-400"
                  : "text-slate-700 dark:text-slate-300"
              }`}
            >
              {formatClock(match.white_clock_ms)}
            </span>
          </div>
        </section>

        <aside className="flex flex-col rounded-md border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
          <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
            Moves
          </h2>
          <div className="mt-3 max-h-[420px] flex-1 overflow-y-auto">
            {movePairs.length === 0 ? (
              <p className="text-sm text-slate-500 dark:text-slate-400">
                No moves yet. Drag a piece on the board to play.
              </p>
            ) : (
              <ol className="space-y-1 font-mono text-sm">
                {movePairs.map((pair) => (
                  <li
                    key={pair.moveNumber}
                    className="grid grid-cols-[2.5rem_1fr_1fr] gap-2 rounded px-1 py-0.5 hover:bg-slate-50 dark:hover:bg-slate-800/50"
                  >
                    <span className="text-slate-400">{pair.moveNumber}.</span>
                    <span className="text-slate-900 dark:text-slate-100">
                      {pair.white ?? ""}
                    </span>
                    <span className="text-slate-900 dark:text-slate-100">
                      {pair.black ?? ""}
                    </span>
                  </li>
                ))}
              </ol>
            )}
          </div>
        </aside>
      </div>
    </main>
  );
}
