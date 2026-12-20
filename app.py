"""FastAPI entry point for the local Mira receptionist."""

import os
import sqlite3
import subprocess
import time
from contextlib import asynccontextmanager, closing
from typing import Literal
from uuid import UUID

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

import concierge
import mira

load_dotenv(mira.ROOT / ".env", encoding="utf-8-sig", interpolate=False)
frontend = mira.ROOT / "frontend"


@asynccontextmanager
async def lifespan(app: FastAPI):
    mira.init()
    yield

app = FastAPI(title="Mira Hotel Reception", lifespan=lifespan)

app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=[
        "localhost",
        "127.0.0.1",
        "miraagent.onrender.com"
    ]
)

app.mount("/static", StaticFiles(directory=frontend), name="static")


@app.middleware("http")
async def browser_access(request: Request, call_next):
    origin = request.headers.get("origin")
    if (
        request.method == "POST"
        and origin
        and origin != str(request.base_url).rstrip("/")
    ):
        return JSONResponse({"detail": "Open Mira from this server."}, status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Frame-Options"] = "DENY"
    return response


class ChatMessage(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    owner: UUID
    msg: str = Field(min_length=1, max_length=350)


class Speech(ChatMessage):
    msg: str = Field(min_length=1, max_length=800)


class DeskRequest(BaseModel):
    owner: UUID
    msg: Literal[
        "",
        "Open",
        "In progress",
        "Resolved",
        "ETA 10",
        "ETA 20",
        "ETA 30",
        "ETA 60",
        "Clear ETA",
    ] = ""
    ref: str = Field(default="", max_length=8)


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(frontend / "index.html")


@app.get("/api/health")
def health():
    return {
        "status": "running",
        "groq_configured": concierge.configured(),
        "windows_voice": os.name == "nt",
    }


@app.post("/api/chat")
def chat(body: ChatMessage):
    answer, source = mira.respond(str(body.owner), body.msg)
    return {"answer": answer, "source": source}


@app.post("/api/voice")
def voice(body: Speech):
    if os.name != "nt":
        raise HTTPException(501, "Select a browser voice on this device.")
    try:
        return Response(mira.windows_voice(body.msg), media_type="audio/wav")
    except (OSError, subprocess.SubprocessError, ValueError):
        raise HTTPException(
            503, "Windows speech unavailable. Select a browser voice."
        ) from None


@app.post("/api/desk")
def desk(body: DeskRequest):
    """Read this browser's activity and apply optional staff updates."""
    owner, action, ref = str(body.owner), body.msg, body.ref
    with closing(sqlite3.connect(mira.DB, timeout=12)) as db, db:
        if action:
            db.execute("BEGIN IMMEDIATE")
            job = db.execute(
                "SELECT team,status FROM jobs WHERE owner=? AND ref=?", (owner, ref)
            ).fetchone()
            if not job:
                raise HTTPException(404, "Unknown request")
            if action in ("Open", "In progress", "Resolved"):
                db.execute("UPDATE jobs SET status=? WHERE ref=?", (action, ref))
                if action == "Resolved":
                    db.execute("DELETE FROM estimates WHERE ref=?", (ref,))
            else:
                if job[0] != "Housekeeping" or job[1] == "Resolved":
                    raise HTTPException(409, "Choose an open housekeeping ticket.")
                due = (
                    None
                    if action == "Clear ETA"
                    else int(time.time()) + 60 * int(action.split()[1])
                )
                db.execute("REPLACE INTO estimates(ref,due) VALUES(?,?)", (ref, due))
        jobs = db.execute(
            """SELECT j.ref,j.team,j.note,j.status,e.due
                          FROM jobs j LEFT JOIN estimates e ON j.ref=e.ref
                          WHERE j.owner=? ORDER BY j.rowid DESC""",
            (owner,),
        ).fetchall()
        stays = db.execute(
            """SELECT ref,room,start,end,guests,total FROM stays
                           WHERE owner=? ORDER BY rowid DESC""",
            (owner,),
        ).fetchall()
    return {
        "jobs": jobs,
        "stays": stays,
        "mode": "Groq configured"
        if concierge.configured()
        else "Local only • set GROQ_API_KEY in .env",
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
