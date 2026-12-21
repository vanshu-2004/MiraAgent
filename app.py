"""FastAPI entry point for the local Mira receptionist."""

"""FastAPI entry point for the Mira receptionist."""

import os
import sqlite3
import subprocess
import time

from contextlib import asynccontextmanager, closing
from typing import Literal
from uuid import UUID

from dotenv import load_dotenv

from fastapi import (
    FastAPI,
    HTTPException,
    Request,
    Response
)

from fastapi.responses import (
    FileResponse,
    JSONResponse
)

from fastapi.staticfiles import StaticFiles

from pydantic import (
    BaseModel,
    ConfigDict,
    Field
)

from starlette.middleware.trustedhost import (
    TrustedHostMiddleware
)

import booking
import concierge
import mira


# --------------------------------------------------
# 1. Load environment variables
# --------------------------------------------------

load_dotenv(
    mira.ROOT / ".env",
    encoding="utf-8-sig",
    interpolate=False
)

hosted = (
    os.getenv("MIRA_HOSTED") == "1"
    or bool(os.getenv("RENDER_EXTERNAL_HOSTNAME"))
)


domain = (
    os.getenv("RENDER_EXTERNAL_HOSTNAME")
    or os.getenv("MIRA_PUBLIC_HOST")
)


# --------------------------------------------------
# 3. Database and frontend configuration
# --------------------------------------------------

if os.getenv("MIRA_DATA_DIR"):

    mira.DB = (
        mira.Path(os.environ["MIRA_DATA_DIR"])
        / "demo.sqlite3"
    )

    mira.DB.parent.mkdir(
        parents=True,
        exist_ok=True
    )

frontend = mira.ROOT / "frontend"


# --------------------------------------------------
# 4. Initialize database on application startup
# --------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):

    mira.init()

    yield


# --------------------------------------------------
# 5. Create FastAPI application
# --------------------------------------------------

app = FastAPI(

    title="Mira Hotel Reception",

    lifespan=lifespan,

    docs_url=None if hosted else "/docs",

    redoc_url=None if hosted else "/redoc",

    openapi_url=None if hosted else "/openapi.json",

)


# --------------------------------------------------
# 6. Configure allowed hosts
# --------------------------------------------------

app.add_middleware(

    TrustedHostMiddleware,

    allowed_hosts=[

        "localhost",
        "127.0.0.1"

    ] + ([domain] if domain else []),

)


# Serve frontend files

app.mount(

    "/static",

    StaticFiles(directory=frontend),

    name="static"

)


# --------------------------------------------------
# 7. Application security middleware
# --------------------------------------------------

@app.middleware("http")
async def browser_access(request: Request, call_next):

    # Render health check

    if (
        request.url.path == "/healthz"
        and request.method == "GET"
    ):

        return JSONResponse({
            "status": "ok"
        })

    # Validate request origin

    origin = request.headers.get("origin")

    expected_origin = (

        "https://" + domain

        if domain

        else str(request.base_url).rstrip("/")

    )

    if (

        request.method == "POST"

        and origin

        and origin != expected_origin

    ):

        return JSONResponse(

            {
                "detail": "Open Mira from this server."
            },

            status_code=403

        )

    response = await call_next(request)

    response.headers["Cache-Control"] = "no-store"

    response.headers["X-Frame-Options"] = "DENY"

    return response


# --------------------------------------------------
# 8. Customer message validation
# --------------------------------------------------

class ChatMessage(BaseModel):

    model_config = ConfigDict(
        str_strip_whitespace=True
    )

    owner: UUID

    msg: str = Field(
        min_length=1,
        max_length=350
    )


# --------------------------------------------------
# 9. Speech validation
# --------------------------------------------------

class Speech(ChatMessage):

    msg: str = Field(
        min_length=1,
        max_length=800
    )


# --------------------------------------------------
# 10. Hotel desk request validation
# --------------------------------------------------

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

    ref: str = Field(
        default="",
        max_length=8
    )


# --------------------------------------------------
# 11. Homepage
# --------------------------------------------------

@app.get("/", include_in_schema=False)
def home():

    return FileResponse(
        frontend / "index.html"
    )


# --------------------------------------------------
# 12. Application health check
# --------------------------------------------------

@app.get("/api/health")
def health():

    return {

        "status": "running",

        "groq_configured": concierge.configured(),

        "windows_voice": os.name == "nt",

    }


# --------------------------------------------------
# 13. Customer conversation API
# --------------------------------------------------

@app.post("/api/chat")
def chat(body: ChatMessage):

    answer, source = mira.respond(

        str(body.owner),

        body.msg

    )

    return {

        "answer": answer,

        "source": source

    }


# --------------------------------------------------
# 14. Guest registration validation
# --------------------------------------------------

class Guest(BaseModel):

    model_config = ConfigDict(

        str_strip_whitespace=True,

        extra="forbid"

    )

    owner: UUID

    token: str = Field(

        pattern=r"^[a-f0-9]{24}$"

    )

    name: str = Field(

        min_length=2,

        max_length=60,

        pattern=r"^[\p{L}\p{M} .'-]+$"

    )

    phone: str = Field(

        pattern=r"^[0-9]{10}$"

    )

    age: int = Field(

        ge=18,

        le=120

    )


# --------------------------------------------------
# 15. Process guest registration
# --------------------------------------------------

@app.post("/api/guest")
def guest(body: Guest):

    if not any(
        c.isalpha()
        for c in body.name
    ):

        raise HTTPException(

            422,

            "Please enter a valid name."

        )

    return {

        "answer": mira.details(

            str(body.owner),

            body.token,

            body.name,

            body.phone,

            body.age

        ),

        "source": "Hotel desk",

    }


# --------------------------------------------------
# 16. Text-to-speech API
# --------------------------------------------------

@app.post("/api/voice")
def voice(body: Speech):

    if os.name != "nt":

        raise HTTPException(

            501,

            "Select a browser voice on this device."

        )

    try:

        return Response(

            mira.windows_voice(body.msg),

            media_type="audio/wav"

        )

    except (

        OSError,

        subprocess.SubprocessError,

        ValueError

    ):

        raise HTTPException(

            503,

            "Windows speech unavailable. "
            "Select a browser voice."

        ) from None


# --------------------------------------------------
# 17. Hotel desk and room inventory API
# --------------------------------------------------

@app.post("/api/desk")
def desk(body: DeskRequest):

    owner = str(body.owner)

    action = body.msg

    ref = body.ref

    with closing(

        sqlite3.connect(
            mira.DB,
            timeout=12
        )

    ) as db, db:

        # Update service requests

        if action:

            db.execute("BEGIN IMMEDIATE")

            job = db.execute(

                """
                SELECT team, status

                FROM jobs

                WHERE owner = ?

                AND ref = ?
                """,

                (owner, ref)

            ).fetchone()

            if not job:

                raise HTTPException(

                    404,

                    "Unknown request"

                )

            if action in (

                "Open",

                "In progress",

                "Resolved"

            ):

                db.execute(

                    """
                    UPDATE jobs

                    SET status = ?

                    WHERE ref = ?
                    """,

                    (action, ref)

                )

                if action == "Resolved":

                    db.execute(

                        """
                        DELETE FROM estimates

                        WHERE ref = ?
                        """,

                        (ref,)

                    )

            else:

                if (

                    job[0] != "Housekeeping"

                    or job[1] == "Resolved"

                ):

                    raise HTTPException(

                        409,

                        "Choose an open housekeeping ticket."

                    )

                due = (

                    None

                    if action == "Clear ETA"

                    else int(time.time())
                    + 60 * int(action.split()[1])

                )

                db.execute(

                    """
                    REPLACE INTO estimates(
                        ref,
                        due
                    )

                    VALUES(?, ?)
                    """,

                    (ref, due)

                )


        # Retrieve housekeeping and service requests

        jobs = db.execute(

            """
            SELECT

                j.ref,
                j.team,
                j.note,
                j.status,
                e.due

            FROM jobs j

            LEFT JOIN estimates e

            ON j.ref = e.ref

            WHERE j.owner = ?

            ORDER BY j.rowid DESC
            """,

            (owner,)

        ).fetchall()


        # Retrieve customer reservations

        stays = db.execute(

            """
            SELECT

                ref,
                room,
                start,
                end,
                guests,
                total,
                number,
                payment

            FROM stays

            WHERE owner = ?

            ORDER BY rowid DESC
            """,

            (owner,)

        ).fetchall()


        # Calculate available rooms

        current = str(mira.today())

        stock = booking.counts(

            db,

            current,

            booking.add_days(current, 1)

        )


        # Retrieve current conversation

        state = mira.load_state(

            db,

            owner

        )


        # Return only necessary booking information

        draft = {

            key: state[key]

            for key in (

                "step",
                "room",
                "start",
                "end",
                "guests",
                "total",
                "token",
                "payment",

            )

            if key in state

        }


    return {

        "tonight": current,

        "stock": stock,

        "draft": draft,

        "jobs": jobs,

        "stays": stays,

        "mode": (

            "Groq configured"

            if concierge.configured()

            else "Local only • set GROQ_API_KEY in .env"

        ),

    }


# --------------------------------------------------
# 18. Run FastAPI server
# --------------------------------------------------

if __name__ == "__main__":

    import uvicorn

    uvicorn.run(

        app,

        host="127.0.0.1",

        port=8000

    )