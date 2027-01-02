from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.db import SessionLocal
from app.models import Match, MatchStatus, MoveEvent
from app.routers.matches import serialize_match
from app.schemas.match import SubmitMovePayload
from app.services.chess_engine import (
    IllegalMoveError,
    apply_move,
    build_pgn,
    compute_live_clocks,
)
from app.services.tournament import advance_winner
from app.ws.manager import manager

router = APIRouter(tags=["ws"])


def _load_match(db: Session, match_id: UUID) -> Match | None:
    stmt = (
        select(Match)
        .where(Match.id == match_id)
        .options(
            selectinload(Match.white_participant),
            selectinload(Match.black_participant),
            selectinload(Match.moves),
        )
    )
    return db.scalar(stmt)


async def _send_error(ws: WebSocket, message: str) -> None:
    await ws.send_json({"type": "move_error", "payload": {"message": message}})


@router.websocket("/ws/match/{match_id}")
async def match_websocket(websocket: WebSocket, match_id: UUID) -> None:
    # Short-lived DB session: never hold a pooled connection open for the WS lifetime.
    with SessionLocal() as db:
        match = _load_match(db, match_id)
        if match is None:
            # Accept before closing so browsers receive WS code 4404 instead of HTTP 403 (1006).
            await websocket.accept()
            await websocket.close(code=4404)
            return
        initial = serialize_match(match).model_dump(mode="json")

    await manager.connect(match_id, websocket)
    try:
        await websocket.send_json({"type": "match_state", "payload": initial})

        while True:
            try:
                data = await websocket.receive_json()
            except (ValueError, KeyError, TypeError):
                await _send_error(websocket, "Invalid JSON payload")
                continue

            if not isinstance(data, dict):
                await _send_error(websocket, "Message must be a JSON object")
                continue

            msg_type = data.get("type")
            payload = data.get("payload", {})
            if not isinstance(payload, dict):
                await _send_error(websocket, "Message payload must be an object")
                continue

            if msg_type == "submit_move":
                await _handle_submit_move(websocket, match_id, payload)
            elif msg_type == "clock_tap":
                await _handle_clock_tap(websocket, match_id, payload)
            elif msg_type == "undo_move":
                await _send_error(
                    websocket,
                    "undo_move is enabled in Day 2 once staff auth is wired",
                )
            else:
                await _send_error(websocket, f"Unknown event type: {msg_type}")
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(match_id, websocket)


async def _handle_submit_move(
    websocket: WebSocket, match_id: UUID, payload: dict
) -> None:
    try:
        parsed = SubmitMovePayload.model_validate(payload)
    except ValidationError as exc:
        await _send_error(
            websocket, f"Invalid submit_move payload: {exc.errors()[0]['msg']}"
        )
        return

    # TODO(Day 2): Replace non-empty token check with real JWT / BoardDeviceToken validation.
    if not settings.allow_dev_ws_tokens and not parsed.token.strip():
        await _send_error(websocket, "Authentication token required")
        return

    async with manager.lock_for(match_id):
        with SessionLocal() as db:
            match = _load_match(db, match_id)
            if match is None or match.status != MatchStatus.LIVE.value:
                await _send_error(websocket, "Match is not live")
                return

            try:
                res = apply_move(
                    match.current_fen,
                    parsed.from_square,
                    parsed.to,
                    parsed.promotion,
                )
            except IllegalMoveError as exc:
                await _send_error(websocket, str(exc))
                return

            now = datetime.now(timezone.utc)
            w_ms, b_ms = compute_live_clocks(
                white_clock_ms=match.white_clock_ms,
                black_clock_ms=match.black_clock_ms,
                clock_running_side=match.clock_running_side,
                clock_updated_at=match.clock_updated_at,
                now=now,
            )
            next_ply = (match.moves[-1].ply + 1) if match.moves else 1
            white_name = (
                match.white_participant.display_name if match.white_participant else None
            )
            black_name = (
                match.black_participant.display_name if match.black_participant else None
            )
            new_pgn = build_pgn(
                [m.uci for m in match.moves] + [res.uci],
                white_name=white_name,
                black_name=black_name,
                result=res.result,
            )

            event = MoveEvent(
                match_id=match.id,
                ply=next_ply,
                san=res.san,
                uci=res.uci,
                fen_after=res.fen_after,
                source=parsed.source.value,
                white_clock_ms=w_ms,
                black_clock_ms=b_ms,
            )
            db.add(event)

            match.current_fen = res.fen_after
            match.pgn = new_pgn
            match.white_clock_ms = w_ms
            match.black_clock_ms = b_ms
            if match.clock_running_side is not None:
                match.clock_updated_at = now
            if res.is_game_over:
                match.status = MatchStatus.FINISHED.value
                match.result = res.result
                match.clock_running_side = None
                advance_winner(db, match)

            new_status = match.status
            new_result = match.result
            new_clock_running_side = match.clock_running_side

            try:
                db.commit()
                db.refresh(event)
            except IntegrityError:
                db.rollback()
                await _send_error(websocket, "Concurrent move conflict, please retry")
                return

            event_id = str(event.id)
            event_source = event.source
            event_created_at = (
                event.created_at.isoformat() if event.created_at else now.isoformat()
            )

    await manager.broadcast(
        match_id,
        {
            "type": "move_applied",
            "payload": {
                "id": event_id,
                "ply": next_ply,
                "san": res.san,
                "uci": res.uci,
                "fen": res.fen_after,
                "pgn": new_pgn,
                "source": event_source,
                "white_clock_ms": w_ms,
                "black_clock_ms": b_ms,
                "clock_running_side": new_clock_running_side,
                "status": new_status,
                "result": new_result,
                "created_at": event_created_at,
            },
        },
    )


async def _handle_clock_tap(
    websocket: WebSocket, match_id: UUID, payload: dict
) -> None:
    token = str(payload.get("token") or "").strip()
    # TODO(Day 2): Replace non-empty token check with real BoardDeviceToken validation.
    if not settings.allow_dev_ws_tokens and not token:
        await _send_error(websocket, "Authentication token required")
        return

    side = str(payload.get("side", "")).upper()
    if side not in {"WHITE", "BLACK"}:
        await _send_error(websocket, "clock_tap side must be WHITE or BLACK")
        return

    async with manager.lock_for(match_id):
        with SessionLocal() as db:
            match = _load_match(db, match_id)
            if match is None or match.status != MatchStatus.LIVE.value:
                await _send_error(websocket, "Match is not live")
                return

            if match.clock_running_side is not None and match.clock_running_side != side:
                await _send_error(websocket, "It is not this side's active clock")
                return

            now = datetime.now(timezone.utc)
            w_ms, b_ms = compute_live_clocks(
                white_clock_ms=match.white_clock_ms,
                black_clock_ms=match.black_clock_ms,
                clock_running_side=match.clock_running_side,
                clock_updated_at=match.clock_updated_at,
                now=now,
            )
            next_side = "BLACK" if side == "WHITE" else "WHITE"
            match.white_clock_ms = w_ms
            match.black_clock_ms = b_ms
            match.clock_running_side = next_side
            match.clock_updated_at = now
            try:
                db.commit()
            except Exception:
                db.rollback()
                await _send_error(websocket, "Failed to update clock")
                return

    await manager.broadcast(
        match_id,
        {
            "type": "clock_sync",
            "payload": {
                "white_clock_ms": w_ms,
                "black_clock_ms": b_ms,
                "clock_running_side": next_side,
                "server_ts": now.isoformat(),
            },
        },
    )
