"""Mira • loopback-only hotel simulation. Python 3.10+."""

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

ROOT = Path(__file__).resolve().parent

DATA_DIR = Path(os.getenv("MIRA_DATA_DIR", str(ROOT)))

DATA_DIR.mkdir(parents=True, exist_ok=True)

DB = DATA_DIR / "demo.sqlite3"
FAQ = json.loads((ROOT / "hotel.json").read_text(encoding="utf8"))
ROOMS = {"Classic": (3000, 2, 2), "Deluxe": (4500, 3, 2), "Suite": (7000, 4, 1)}
SAMPLES = {
    "arrival": "check in|checkout|check out|checkin|early arrival|late departure|when can I leave|arrival time",
    "breakfast": "breakfast|morning meal|breakfast included|when is breakfast served",
    "wifi": "wifi|wi fi|internet|wireless access|internet password",
    "parking": "parking|park my car|car park",
    "pets": "pets|pet policy|bring my dog|cats allowed",
    "airport": "airport transfer|airport pickup|airport cab|airport shuttle",
    "location": "location|address|where is the hotel|where are you located",
    "dining": "dinner|restaurant|room service|dining|order food",
    "access": "wheelchair|accessible room|step free|accessibility",
    "cancel": "cancellation|refund policy|cancel my booking",
    "luggage": "luggage|store bags|bag storage",
    "pool": "pool|swimming",
    "gym": "gym|fitness center",
}


def grams(s):
    return Counter(s[i : i + 3] for i in range(len(s) - 2))


def similarity(a, b):
    return sum(v * b[k] for k, v in a.items()) / max(
        1, math.sqrt(sum(v * v for v in a.values()) * sum(v * v for v in b.values()))
    )


examples = [
    (k, p, grams(" " + p + " ")) for k, v in SAMPLES.items() for p in v.split("|")
]


def lookup(t):
    # Nearest-example retrieval. Only approved hotel text can be returned.
    q = grams(" " + t + " ")
    matches = {k for k, p, _ in examples if " " + p + " " in " " + t + " "}
    if not matches:
        score, key = max((similarity(q, v), k) for k, p, v in examples)
        if score >= 0.60:
            matches.add(key)
    return " ".join(FAQ[k] for k in FAQ if k in matches)


def today():
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).date()


def init():
    with closing(sqlite3.connect(DB)) as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS stays(ref TEXT PRIMARY KEY,owner TEXT,room TEXT,start TEXT,end TEXT,guests INTEGER,total INTEGER);
        CREATE TABLE IF NOT EXISTS jobs(ref TEXT PRIMARY KEY,owner TEXT,team TEXT,note TEXT,status TEXT);
        CREATE TABLE IF NOT EXISTS estimates(ref TEXT PRIMARY KEY, due INTEGER);
        CREATE TABLE IF NOT EXISTS sessions(owner TEXT PRIMARY KEY,data TEXT);
        """)


def choices(c, s):
    result = []
    for name, (rate, cap, stock) in ROOMS.items():
        count = c.execute(
            "SELECT count(*) FROM stays WHERE room=? AND start<? AND end>?",
            (name, s["end"], s["start"]),
        ).fetchone()[0]
        if count < stock and cap >= s["guests"] and rate <= s.get("budget", 999999):
            result.append(name)
    return result


def handle(c, owner, s, msg):
    t = " ".join(re.sub("[^a-z0-9 -]", " ", msg.lower().replace(",", "")).split())
    t = re.sub(r"(?<!\d)-(?!\d)", " ", t)
    has = lambda pattern: re.search(r"\b(?:" + pattern + r")\b", t)
    ref = secrets.token_hex(4).upper()
    if has("fire|smoke in|emergency|unconscious|chest pain|danger|can t breathe"):
        s.clear()
        return "Please contact local emergency services and hotel security immediately. This demo cannot call anyone."
    if has("reset|start over|discard|never mind|no|cancel") and t in (
        "reset",
        "start over",
        "discard",
        "never mind",
        "no",
        "cancel",
    ):
        s.clear()
        return "Draft cleared. Existing bookings and tickets are unchanged."
    if has(
        "do not confirm|don t confirm|do not book|don t book|cancel my request|cancel request"
    ):
        s.clear()
        return "Draft discarded. Saved items are unchanged."
    if s.pop("offer_cleaning", False) and t in (
        "yes",
        "yes please",
        "please do",
        "sure",
        "ok",
        "okay",
    ):
        t = msg = "please clean my room"
    if t in (
        "yes",
        "confirm",
        "confirm booking",
        "yes please",
        "confirm request",
        "book it",
    ):
        if "job" in s:
            team, note = s["job"]
            c.execute(
                "INSERT INTO jobs VALUES(?,?,?,?,?)", (ref, owner, team, note, "Open")
            )
            s.clear()
            return f"Demo ticket {ref} is in the {team} queue. Say status to check progress."
        if not s.get("quoted"):
            return (
                "There is no pending confirmation. Ask for a room or a service first."
            )
        if s["start"] < str(today()) or s["room"] not in choices(c, s):
            s.clear()
            return "That stay is no longer available. Please request a fresh quote."
        c.execute(
            "INSERT INTO stays VALUES(?,?,?,?,?,?,?)",
            (ref, owner, s["room"], s["start"], s["end"], s["guests"], s["total"]),
        )
        s.clear()
        return f"Your demo reservation is confirmed. Reference {ref}. Say status for details."
    # Questions about a visit do not authorize a new ticket.
    cleaning = has(
        "house ?keep(?:er|ers|ing)|cleaners?|cleaning|clean|cleaned|maid|room attendant"
    )
    timing = has(
        "when|what time|how soon|how long|eta|arrive|coming|scheduled|where is|what is the status"
    )
    if (
        cleaning
        and has("usually|typically|generally|on average|how long does it take")
        and not has("human|manager")
    ):
        s.pop("job", None)
        s.pop("quoted", None)
        return None
    if cleaning and timing and not has("human|manager"):
        rows = c.execute(
            """SELECT j.status,e.due,j.note FROM jobs j LEFT JOIN estimates e ON j.ref=e.ref
                         WHERE j.owner=? AND j.team='Housekeeping' AND j.status!='Resolved'
                         ORDER BY j.rowid DESC""",
            (owner,),
        ).fetchall()
        specific = has("clean|cleaning|cleaner|cleaners|cleaned")
        row = next((r for r in rows if not specific or "clean" in r[2].lower()), None)
        s.pop("job", None)
        s.pop("quoted", None)
        if row:
            status, due, _ = row
            if due:
                mins = (due - int(time.time()) + 59) // 60
                if mins > 0:
                    return f"The latest housekeeping request is {status.lower()}. The desk estimates arrival in about {mins} minutes."
                return "The earlier estimate has passed. I don’t have an updated time. Say human to ask for an update."
            return f"Your latest housekeeping request is {status.lower()}. The desk hasn’t added an arrival estimate yet."
        s["offer_cleaning"] = True
        return "I don’t see an active housekeeping request here, so I can’t confirm an arrival time. Would you like me to request a room cleaning?"
    if t.startswith("ask mira "):
        s.pop("job", None)
        s.pop("quoted", None)
        return None
    if has("status|my bookings|my tickets"):
        rows = [
            f"{r} {room} from {a} to {b}, {n} guests, {price} rupees."
            for r, room, a, b, n, price in c.execute(
                "SELECT ref,room,start,end,guests,total FROM stays WHERE owner=?",
                (owner,),
            )
        ]
        rows.extend(
            f"{r} {team}, {state}."
            for r, team, state in c.execute(
                "SELECT ref,team,status FROM jobs WHERE owner=?", (owner,)
            )
        )
        return " ".join(rows[-5:]) or "No saved items in this browser yet."
    team = None
    for pattern, name in [
        ("leak|broken|not working|repair|no hot water", "Maintenance"),
        (
            "towels?|pillows?|clean (?:my |the |our )?room|room clean(?:ing)?|cleaning|house ?keep(?:er|ing)|blankets?",
            "Housekeeping",
        ),
        (
            "complaint|noisy|noise|manager|human|staff|escalate|receptionist",
            "Front desk",
        ),
    ]:
        if has(pattern):
            team = name
            break
    if has("human|manager|receptionist"):
        team = "Front desk"
    if (
        team
        and not has("human|manager|receptionist")
        and has("what|why|how|which|where|does|do you|is it|is there|are there")
    ):
        s.pop("job", None)
        s.pop("quoted", None)
        return None
    if team:
        s.clear()
        s["job"] = [team, msg]
        return f"I can send this to {team} in the demo. “{msg}” Say confirm to create a ticket or discard to stop."
    if has("hi|hello|hey") and len(t.split()) <= 2:
        return "Welcome to Garden House, Jaipur. I’m Mira. Ask about breakfast, compare rooms, or request housekeeping."
    if has(
        "how do|how can i|what should|what can i|why|what are some|recommend places|things to do|tips|places to visit|itinerary|what is the difference"
    ) and not has("book|reserve|password|check in|check out"):
        s.pop("quoted", None)
        s.pop("job", None)
        return None
    if (
        has("price|rates?|compare|room types|cost|prices")
        and has("room|rooms|compare|stay|classic|suite|deluxe|rates?")
        and not has(
            "airport|night[s]?|tomorrow|today|book|available|breakfast|parking|dinner"
        )
    ):
        return (
            "Nightly rates including breakfast are "
            + ", ".join(
                f"{k}, {v[0]} rupees for up to {v[1]}" for k, v in ROOMS.items()
            )
            + "."
        )
    if has("cancel|refund|cancellation"):
        s.clear()
        return FAQ["cancel"]
    if has("change my reservation|modify my booking|change my booking"):
        return "For an existing reservation please ask for a human. I can only revise a draft."
    if has("how much|cost|price|fee") and has("dinner|gym|pool|pet|pets|luggage"):
        return "I have no verified price for that. Say human for a desk ticket."
    if has(
        "what|how|where|can|could|would|which|suggest|recommend|tell|is|are|do|does|explain|give"
    ) and not has(
        "book|reserve|room|rooms|availability|available|guests?|nights?|classic|suite|deluxe|budget|check in|check out|checkin|checkout"
    ):
        if not has(
            "tomorrow|tonight|today|nearby|near|best|around|visit|jaipur|usually|generally|explain|suggest|recommend"
        ):
            answer = lookup(t)
            if answer:
                return answer
        s.pop("job", None)
        s.pop("quoted", None)
        return None
    if has(
        "day after tomorrow|monday|tuesday|wednesday|thursday|friday|saturday|sunday|january|february|march|april|may [0-9]+|june|july|august|september|october|november|december"
    ):
        s.pop("quoted", None)
        return "Please type the arrival date as YYYY-MM-DD so I can verify it."
    a = (
        lookup(t)
        if not has("book|tomorrow|tonight|nights?|availability|reserve|guests?|adults?")
        and not re.search(r"\d{4}-", t)
        else ""
    )
    if a:
        return a
    for i, w in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve".split()
    ):
        t = re.sub(r"\b" + w + r"\b", str(i), t)
    t = re.sub(r"\b(\d+) thousand\b", lambda m: str(int(m[1]) * 1000), t)
    if t.isdigit() and "start" in s:
        if not 1 <= s.get("nights", 0) <= 30:
            t += " nights"
        elif not 1 <= s.get("guests", 0) <= 4:
            t += " guests"
    t = re.sub(r"\b(?:for a|one) night\b", "1 night", t)
    dates = re.findall(r"\b\d{4}-\d{2}-\d{2}\b", t)
    n = has(r"(\d+) nights?")
    g = has(r"(\d+) (?:guests?|adults?|people|persons?)") or has(
        r"for (\d+)(?! nights?| rooms?)"
    )
    budget = has(r"(?:under|budget|below|up to|within) (?:of )?(?:rs )?(\d+)")
    room = next((k for k in ROOMS if has(k.lower())), None)
    if has(
        r"[2-9] rooms|multiple rooms|children|kids|connecting rooms|per stay|total budget|whole stay"
    ):
        s.clear()
        return "I quote one room with a nightly budget. Say human for a custom arrangement."
    if t in ("room", "rooms", "i need a room") and not (
        dates
        or n
        or g
        or budget
        or room
        or has(
            "book|booking|reserve|reservation|availability|available|today|tomorrow|tonight|cheapest|remove budget"
        )
    ):
        return "Say compare rooms, or ask for a room tomorrow for two nights."
    if not (
        dates
        or n
        or g
        or budget
        or room
        or has(
            "book|booking|reserve|reservation|availability|available|today|tomorrow|tonight|cheapest|remove budget"
        )
    ):
        s.pop("quoted", None)
        s.pop("job", None)
        return None
    s.pop("job", None)
    s.pop("quoted", None)
    if dates:
        try:
            start = dt.date.fromisoformat(dates[0])
            if len(dates) > 1:
                s["nights"] = (dt.date.fromisoformat(dates[1]) - start).days
        except ValueError:
            return "Please use a valid date like year dash month dash day."
        s["start"] = str(start)
    elif has("today|tonight|tomorrow"):
        s["start"] = str(today() + dt.timedelta(days=int("tomorrow" in t)))
    if g:
        s["guests"] = int(g[1])
    if n:
        s["nights"] = int(n[1])
    if budget:
        s["budget"] = int(budget[1]) - int(
            t.startswith(("under ", "below ")) or " under " in t or " below " in t
        )
    if has("remove budget"):
        s.pop("budget", None)
    if room:
        s["preferred"] = room
    if has("cheapest"):
        s.pop("preferred", None)
    if (
        "start" not in s
        or s["start"] < str(today())
        or s["start"] > str(today() + dt.timedelta(days=365))
    ):
        return "When will you arrive? Say today, tomorrow or type a date within a year as YYYY-MM-DD."
    if not 1 <= s.get("nights", 0) <= 30:
        return "How long will you stay? Say a number from 1 to 30 followed by nights."
    if not 1 <= s.get("guests", 0) <= 4:
        return (
            "How many guests? Say 1 to 4 followed by guests, or say human for groups."
        )
    s["end"] = str(dt.date.fromisoformat(s["start"]) + dt.timedelta(days=s["nights"]))
    options = choices(c, s)
    if not options:
        return "No match for your dates, capacity and budget. Try remove budget, different dates or human."
    if s.get("preferred", options[0]) not in options:
        return (
            "That category doesn’t fit. Available choices are "
            + ", ".join(options)
            + ". Say a room name to see its quote."
        )
    name = s["room"] = s.get("preferred", options[0])
    rate = ROOMS[name][0]
    total = s["total"] = rate * s["nights"]
    s["quoted"] = True
    return f"{name} for {s['guests']} guests from {s['start']} to {s['end']}. {s['nights']} nights at {rate} rupees, {total} rupees total including breakfast and taxes. Say confirm, change details, or discard."


def respond(owner, msg):
    with closing(sqlite3.connect(DB, timeout=12)) as c, c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT data FROM sessions WHERE owner=?", (owner,)).fetchone()
        state = json.loads(row[0]) if row else {}
        answer = handle(c, owner, state, msg)
        c.execute("REPLACE INTO sessions VALUES(?,?)", (owner, json.dumps(state)))
    # Keep network calls outside SQLite's write transaction.
    if answer is None:
        return concierge.general(re.sub(r"^ask mira +", "", msg, flags=re.I), FAQ)
    return answer, "Hotel desk"


def turn(owner, msg):
    return respond(owner, msg)[0]


def windows_voice(message):
    if os.name != "nt":
        raise ValueError("Windows required")
    script = """
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Speech
$v=New-Object System.Speech.Synthesis.SpeechSynthesizer
$m=New-Object System.IO.MemoryStream
$v.SetOutputToWaveStream($m)
$v.Speak([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($env:MIRA_TEXT)))
$v.SetOutputToNull()
[Console]::Write([Convert]::ToBase64String($m.ToArray()))
$v.Dispose()
"""
    result = subprocess.check_output(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
        env={
            **{k: v for k, v in os.environ.items() if k != "GROQ_API_KEY"},
            "MIRA_TEXT": base64.b64encode(message.encode()).decode(),
        },
        timeout=25,
    )
    return base64.b64decode(result)
