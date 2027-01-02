from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.routers import matches, tournaments
from app.ws import match_ws

app = FastAPI(title="The Roook API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(matches.router)
app.include_router(tournaments.router)
app.include_router(match_ws.router)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
