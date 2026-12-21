"""Mira • loopback-only hotel simulation. Python 3.10+."""

"""Mira - AI Hotel Receptionist. Python 3.10+."""

import base64
import datetime as dt
import json
import math
import os
import re
import secrets
import sqlite3
import subprocess
import time

from collections import Counter
from contextlib import closing
from pathlib import Path

import concierge
import booking


# --------------------------------------------------
# 1. Project and database configuration
# --------------------------------------------------

ROOT = Path(__file__).resolve().parent

DATA_DIR = Path(
    os.getenv("MIRA_DATA_DIR", str(ROOT))
)

DATA_DIR.mkdir(
    parents=True,
    exist_ok=True
)

DB = DATA_DIR / "demo.sqlite3"

FAQ = json.loads(
    (ROOT / "hotel.json").read_text(
        encoding="utf8"
    )
)


# --------------------------------------------------
# 2. Hotel FAQ keywords
# --------------------------------------------------

SAMPLES = {

    "arrival": (
        "check in|checkout|check out|checkin|"
        "early arrival|late departure|"
        "when can I leave|arrival time"
    ),

    "breakfast": (
        "breakfast|morning meal|"
        "breakfast included|"
        "when is breakfast served"
    ),

    "wifi": (
        "wifi|wi fi|internet|"
        "wireless access|internet password"
    ),

    "parking": (
        "parking|park my car|car park"
    ),

    "pets": (
        "pets|pet policy|bring my dog|"
        "cats allowed"
    ),

    "airport": (
        "airport transfer|airport pickup|"
        "airport cab|airport shuttle"
    ),

    "location": (
        "location|address|where is the hotel|"
        "where are you located"
    ),

    "dining": (
        "dinner|restaurant|room service|"
        "dining|order food"
    ),

    "access": (
        "wheelchair|accessible room|"
        "step free|accessibility"
    ),

    "cancel": (
        "cancellation|refund policy|"
        "cancel my booking"
    ),

    "luggage": (
        "luggage|store bags|bag storage"
    ),

    "pool": (
        "pool|swimming"
    ),

    "gym": (
        "gym|fitness center"
    ),
}


# --------------------------------------------------
# 3. Text processing
# --------------------------------------------------

def grams(s):

    return Counter(
        s[i:i + 3]
        for i in range(len(s) - 2)
    )


def similarity(a, b):

    numerator = sum(
        v * b[k]
        for k, v in a.items()
    )

    denominator = max(
        1,
        math.sqrt(
            sum(v * v for v in a.values())
            *
            sum(v * v for v in b.values())
        )
    )

    return numerator / denominator


examples = [

    (
        k,
        p,
        grams(" " + p + " ")
    )

    for k, v in SAMPLES.items()

    for p in v.split("|")
]


# --------------------------------------------------
# 4. Retrieve hotel information from hotel.json
# --------------------------------------------------

def lookup(t):

    q = grams(" " + t + " ")

    matches = {

        k

        for k, p, _ in examples

        if " " + p + " " in " " + t + " "
    }

    if not matches:

        score, key = max(

            (similarity(q, v), k)

            for k, p, v in examples
        )

        if score >= 0.60:

            matches.add(key)

    return " ".join(

        FAQ[k]

        for k in FAQ

        if k in matches
    )


# --------------------------------------------------
# 5. Current date according to Indian time
# --------------------------------------------------

def today():

    return dt.datetime.now(

        dt.timezone(
            dt.timedelta(
                hours=5,
                minutes=30
            )
        )

    ).date()


# --------------------------------------------------
# 6. Initialize SQLite database
# --------------------------------------------------

def init():

    with closing(sqlite3.connect(DB)) as c:

        c.executescript("""

        CREATE TABLE IF NOT EXISTS stays(

            ref TEXT PRIMARY KEY,
            owner TEXT,
            room TEXT,
            start TEXT,
            end TEXT,
            guests INTEGER,
            total INTEGER

        );

        CREATE TABLE IF NOT EXISTS jobs(

            ref TEXT PRIMARY KEY,
            owner TEXT,
            team TEXT,
            note TEXT,
            status TEXT

        );

        CREATE TABLE IF NOT EXISTS estimates(

            ref TEXT PRIMARY KEY,
            due INTEGER

        );

        CREATE TABLE IF NOT EXISTS sessions(

            owner TEXT PRIMARY KEY,
            data TEXT

        );

        """)

        # Initialize room inventory and booking tables

        booking.initialize(c, today())


# --------------------------------------------------
# 7. Main conversation handler
# --------------------------------------------------

def handle(c, owner, s, msg):

    # Normalize customer input

    t = " ".join(

        re.sub(
            "[^a-z0-9 -]",
            " ",
            msg.lower().replace(",", "")
        ).split()

    )

    t = re.sub(
        r"(?<!\d)-(?!\d)",
        " ",
        t
    )

    def has(pattern):

        return re.search(
            r"\b(?:" + pattern + r")\b",
            t
        )

    # Generate service request reference

    ref = secrets.token_hex(4).upper()


    # ----------------------------------------------
    # Emergency handling
    # ----------------------------------------------

    if has(
        "fire|smoke in|emergency|"
        "unconscious|chest pain|"
        "danger|can t breathe"
    ):

        s.clear()

        return (
            "Please contact local emergency "
            "services and hotel security immediately. "
            "This demo cannot call anyone."
        )


    # ----------------------------------------------
    # Protect sensitive customer information
    # ----------------------------------------------

    if booking.sensitive(msg):

        return (
            "Please keep personal numbers out of chat. "
            "Use the guest form for demo details "
            "and show ID at check-in."
        )


    # ----------------------------------------------
    # Reset current conversation
    # ----------------------------------------------

    if t in (

        "reset",
        "start over",
        "discard",
        "never mind",
        "no",
        "cancel",

    ):

        s.clear()

        return (
            "Draft cleared. Existing bookings "
            "and tickets are unchanged."
        )


    # ----------------------------------------------
    # Discard pending requests
    # ----------------------------------------------

    if has(
        "do not confirm|don t confirm|"
        "do not book|don t book|"
        "cancel my request|cancel request"
    ):

        s.clear()

        return (
            "Draft discarded. "
            "Saved items are unchanged."
        )


    # ----------------------------------------------
    # Housekeeping request confirmation
    # ----------------------------------------------

    if s.pop("offer_cleaning", False) and t in (

        "yes",
        "yes please",
        "please do",
        "sure",
        "ok",
        "okay",

    ):

        t = msg = "please clean my room"


    # ----------------------------------------------
    # Confirm hotel service ticket
    # ----------------------------------------------

    if "job" in s and t in (

        "yes",
        "confirm",
        "confirm booking",
        "yes please",
        "confirm request",
        "book it",

    ):

        team, note = s["job"]

        c.execute(

            """
            INSERT INTO jobs
            VALUES(?, ?, ?, ?, ?)
            """,

            (
                ref,
                owner,
                team,
                note,
                "Open"
            )
        )

        s.clear()

        return (
            f"Demo ticket {ref} is in the "
            f"{team} queue. "
            "Say status to check progress."
        )


    # ----------------------------------------------
    # Cancellation and refund policy
    # ----------------------------------------------

    if has("cancel|refund|cancellation"):

        s.clear()

        return FAQ["cancel"]


    # ----------------------------------------------
    # Modify existing reservation
    # ----------------------------------------------

    if has(
        "change my reservation|"
        "modify my booking|"
        "change my booking"
    ):

        return (
            "For an existing reservation "
            "please say human to request a review."
        )


    # ----------------------------------------------
    # Connect booking.py
    # ----------------------------------------------

    answer = booking.handle(

        c,
        owner,
        s,
        t,
        today()

    )

    if answer is not None:

        return answer


    # ----------------------------------------------
    # Handle invalid confirmation
    # ----------------------------------------------

    if t in (

        "yes",
        "yes please",
        "confirm",
        "confirm booking",
        "confirm request"

    ):

        return "There is no pending confirmation."


    # ----------------------------------------------
    # Housekeeping and cleaning queries
    # ----------------------------------------------

    cleaning = has(

        "house ?keep(?:er|ers|ing)|"
        "cleaners?|cleaning|clean|"
        "cleaned|maid|room attendant"

    )

    timing = has(

        "when|what time|how soon|"
        "how long|eta|arrive|coming|"
        "scheduled|where is|what is the status"

    )


    # General housekeeping question

    if (

        cleaning

        and has(
            "usually|typically|generally|"
            "on average|how long does it take"
        )

        and not has("human|manager")

    ):

        s.pop("job", None)

        return None


    # Check housekeeping arrival time

    if (

        cleaning
        and timing
        and not has("human|manager")

    ):

        rows = c.execute(

            """
            SELECT
                j.status,
                e.due,
                j.note

            FROM jobs j

            LEFT JOIN estimates e
            ON j.ref = e.ref

            WHERE j.owner = ?

            AND j.team = 'Housekeeping'

            AND j.status != 'Resolved'

            ORDER BY j.rowid DESC
            """,

            (owner,)

        ).fetchall()

        specific = has(
            "clean|cleaning|cleaner|"
            "cleaners|cleaned"
        )

        row = next(

            (
                r for r in rows

                if not specific
                or "clean" in r[2].lower()
            ),

            None

        )

        s.pop("job", None)

        if row:

            status, due, _ = row

            if due:

                mins = (
                    due - int(time.time()) + 59
                ) // 60

                if mins > 0:

                    return (
                        f"The latest housekeeping "
                        f"request is {status.lower()}. "

                        f"The desk estimates arrival "
                        f"in about {mins} minutes."
                    )

                return (
                    "The earlier estimate has passed. "
                    "I don’t have an updated time. "
                    "Say human to ask for an update."
                )

            return (
                f"Your latest housekeeping request "
                f"is {status.lower()}. "

                "The desk hasn’t added an "
                "arrival estimate yet."
            )

        s["offer_cleaning"] = True

        return (
            "I don’t see an active housekeeping "
            "request here, so I can’t confirm "
            "an arrival time. "

            "Would you like me to request "
            "a room cleaning?"
        )


    # ----------------------------------------------
    # Forward general questions to Groq
    # ----------------------------------------------

    if t.startswith("ask mira "):

        s.pop("job", None)

        return None


    # ----------------------------------------------
    # Retrieve previous bookings and service tickets
    # ----------------------------------------------

    if has("status|my bookings|my tickets"):

        rows = [

            (
                f"{r} {room} room "
                f"{number or 'unassigned'} "
                f"from {a} to {b}, "
                f"{n} guests, {price} rupees."
            )

            for r, room, number, a, b, n, price

            in c.execute(

                """
                SELECT
                    ref,
                    room,
                    number,
                    start,
                    end,
                    guests,
                    total

                FROM stays

                WHERE owner = ?
                """,

                (owner,)

            )
        ]

        rows.extend(

            f"{r} {team}, {state}."

            for r, team, state in c.execute(

                """
                SELECT ref, team, status

                FROM jobs

                WHERE owner = ?
                """,

                (owner,)

            )
        )

        return (

            " ".join(rows[-5:])

            or "No saved items in this browser yet."

        )


    # ----------------------------------------------
    # Identify hotel service department
    # ----------------------------------------------

    team = None

    for pattern, name in [

        (

            "leak|broken|not working|"
            "repair|no hot water",

            "Maintenance"

        ),

        (

            "towels?|pillows?|"
            "clean (?:my |the |our )?room|"
            "room clean(?:ing)?|cleaning|"
            "house ?keep(?:er|ing)|blankets?",

            "Housekeeping"

        ),

        (

            "complaint|noisy|noise|"
            "manager|human|staff|"
            "escalate|receptionist",

            "Front desk"

        ),

    ]:

        if has(pattern):

            team = name

            break


    # Transfer to the hotel reception team

    if has("human|manager|receptionist"):

        team = "Front desk"


    # Avoid creating tickets for general questions

    if (

        team

        and not has(
            "human|manager|receptionist"
        )

        and has(
            "what|why|how|which|where|"
            "does|do you|is it|is there|are there"
        )

    ):

        s.pop("job", None)

        return None


    # ----------------------------------------------
    # Create a pending service request
    # ----------------------------------------------

    if team:

        s.clear()

        s["job"] = [team, msg]

        return (

            f"I can send this to {team} "
            f"in the demo. “{msg}” "

            "Say confirm to create a ticket "
            "or discard to stop."

        )


    # ----------------------------------------------
    # Welcome customer
    # ----------------------------------------------

    if (

        has("hi|hello|hey")
        and len(t.split()) <= 2

    ):

        return (

            "Welcome to Garden House, Jaipur. "
            "I’m Mira. "

            "Ask about breakfast, "
            "compare rooms, "
            "or request housekeeping."

        )


    # ----------------------------------------------
    # Handle unfamiliar customer questions
    # ----------------------------------------------

    if has(

        "how do|how can i|what should|"
        "what can i|why|what are some|"
        "recommend places|things to do|"
        "tips|places to visit|itinerary|"
        "what is the difference"

    ) and not has(

        "book|reserve|password|check in|check out"

    ):

        s.pop("job", None)

        return None


    # ----------------------------------------------
    # Avoid providing unverified hotel prices
    # ----------------------------------------------

    if (

        has("how much|cost|price|fee")

        and has(
            "dinner|gym|pool|pet|pets|luggage"
        )

    ):

        return (
            "I have no verified price for that. "
            "Say human for a desk ticket."
        )


    # ----------------------------------------------
    # Search hotel.json for a verified answer
    # ----------------------------------------------

    return lookup(t) or None


# --------------------------------------------------
# 8. Load previous conversation
# --------------------------------------------------

def load_state(c, owner):

    row = c.execute(

        """
        SELECT data

        FROM sessions

        WHERE owner = ?
        """,

        (owner,)

    ).fetchone()

    state = (
        json.loads(row[0])
        if row
        else {}
    )

    # Expire inactive sessions

    if state.get("expires", 0) < time.time():

        return {}

    return state


# --------------------------------------------------
# 9. Save conversation memory
# --------------------------------------------------

def save_state(c, owner, state):

    if state:

        # Session expires after 30 minutes

        state["expires"] = int(time.time()) + 1800

        c.execute(

            """
            REPLACE INTO sessions
            VALUES(?, ?)
            """,

            (
                owner,
                json.dumps(state)
            )

        )

    else:

        c.execute(

            """
            DELETE FROM sessions

            WHERE owner = ?
            """,

            (owner,)

        )


# --------------------------------------------------
# 10. Process guest registration details
# --------------------------------------------------

def details(owner, token, name, phone, age):

    with closing(
        sqlite3.connect(DB, timeout=12)
    ) as c, c:

        c.execute("BEGIN IMMEDIATE")

        # Retrieve the pending booking

        state = load_state(c, owner)

        # Process guest details using booking.py

        answer = booking.accept_details(

            c,
            state,
            today(),
            token,
            name,
            phone,
            age

        )

        # Save updated booking state

        save_state(
            c,
            owner,
            state
        )

        return answer


# --------------------------------------------------
# 11. Generate customer response
# --------------------------------------------------

def respond(owner, msg):

    with closing(
        sqlite3.connect(DB, timeout=12)
    ) as c, c:

        # Prevent concurrent booking conflicts

        c.execute("BEGIN IMMEDIATE")

        # Load customer conversation history

        state = load_state(
            c,
            owner
        )

        # Process customer message

        answer = handle(

            c,
            owner,
            state,
            msg

        )

        # Store updated conversation

        save_state(

            c,
            owner,
            state

        )

    # Use Groq for unanswered general questions
    # after releasing the SQLite transaction

    if answer is None:

        return concierge.general(

            re.sub(
                r"^ask mira +",
                "",
                msg,
                flags=re.I
            ),

            FAQ

        )

    return answer, "Hotel desk"


# --------------------------------------------------
# 12. Return text response
# --------------------------------------------------

def turn(owner, msg):

    return respond(owner, msg)[0]


# --------------------------------------------------
# 13. Windows text-to-speech
# --------------------------------------------------

def windows_voice(message):

    if os.name != "nt":

        raise ValueError("Windows required")

    script = """
$ErrorActionPreference='Stop'

Add-Type -AssemblyName System.Speech

$v=New-Object System.Speech.Synthesis.SpeechSynthesizer

$m=New-Object System.IO.MemoryStream

$v.SetOutputToWaveStream($m)

$v.Speak(
    [Text.Encoding]::UTF8.GetString(
        [Convert]::FromBase64String($env:MIRA_TEXT)
    )
)

$v.SetOutputToNull()

[Console]::Write(
    [Convert]::ToBase64String($m.ToArray())
)

$v.Dispose()
"""

    result = subprocess.check_output(

        [

            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            script

        ],

        env={

            **{

                k: v

                for k, v in os.environ.items()

                if k != "GROQ_API_KEY"

            },

            "MIRA_TEXT": base64.b64encode(
                message.encode()
            ).decode(),

        },

        timeout=25,

    )

    return base64.b64decode(result)