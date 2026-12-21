"""One-room reservations. The caller holds a SQLite write transaction per turn."""

import datetime as dt
import os
import re
import secrets

# Rate per night (INR), sleeping capacity, first number, inventory, sample room features.
ROOMS = {
    "Classic": (3000, 2, 101, 70, "one queen bed"),
    "Deluxe": (4500, 3, 201, 40, "a king bed, a sofa bed and extra floor space"),
}
PAYMENTS = {"cash": "Cash at check-in", "upi": "UPI", "card": "Credit card"}
FORM = "Please enter the lead guest’s name, mobile number and age in the guest form. Use fictional details. Show Aadhaar or another ID at check-in. Never read out the number."
PAY = "How would you like to pay at check-in? Say cash, UPI or credit card. No payment is collected here."


def add_days(day, n):
    return (dt.date.fromisoformat(str(day)) + dt.timedelta(days=n)).isoformat()


def initialize(c, today):
    c.execute("BEGIN IMMEDIATE")
    c.execute(
        "CREATE TABLE IF NOT EXISTS rooms(number INTEGER PRIMARY KEY, category TEXT NOT NULL)"
    )
    c.execute(
        "CREATE TABLE IF NOT EXISTS blocks(number INTEGER, start TEXT, end TEXT, PRIMARY KEY(number,start))"
    )
    cols = {row[1] for row in c.execute("PRAGMA table_info(stays)")}
    for name, kind in [
        ("number", "INTEGER"),
        ("payment", "TEXT"),
        ("guest", "TEXT"),
        ("phone_tail", "TEXT"),
        ("age", "INTEGER"),
    ]:
        if name not in cols:
            c.execute(f"ALTER TABLE stays ADD COLUMN {name} {kind}")
    c.execute("CREATE INDEX IF NOT EXISTS by_room ON stays(number,start,end)")
    first = not c.execute("SELECT 1 FROM rooms LIMIT 1").fetchone()
    for category, (_, _, base, count, _) in ROOMS.items():
        c.executemany(
            "INSERT OR IGNORE INTO rooms VALUES(?,?)",
            [(n, category) for n in range(base, base + count)],
        )
    if first:
        # A new demo gets fictional occupied rooms once. Preserve existing hotels.
        if (
            os.getenv("MIRA_SAMPLE_OCCUPANCY", "1") == "1"
            and not c.execute("SELECT 1 FROM stays LIMIT 1").fetchone()
        ):
            c.executemany(
                "INSERT INTO blocks VALUES(?,?,?)",
                [
                    (i, str(today), add_days(today, 7))
                    for i in [*range(101, 122), *range(201, 211)]
                ],
            )
        for ref, cat, a, b in c.execute(
            "SELECT ref,room,start,end FROM stays WHERE number IS NULL ORDER BY start"
        ).fetchall():
            if cat in ROOMS:
                available = free(c, a, b)[cat]
                if not available:
                    raise RuntimeError(
                        "Old stays exceed room capacity. Check the database before migration."
                    )
                c.execute("UPDATE stays SET number=? WHERE ref=?", (available[0], ref))
        # Invalidate old quotes, never silently confirm them against the new inventory.
        c.execute("DELETE FROM sessions")
    c.commit()


def free(c, a, b):
    out = {k: [] for k in ROOMS}
    # Checkout day is available for another check-in.
    for number, cat in c.execute(
        """SELECT number,category FROM rooms r
      WHERE NOT EXISTS(SELECT 1 FROM stays s WHERE s.number=r.number AND s.start<? AND s.end>?)
      AND NOT EXISTS(SELECT 1 FROM blocks b WHERE b.number=r.number AND b.start<? AND b.end>?)
      ORDER BY number""",
        (b, a, b, a),
    ):
        out[cat].append(number)
    return out


def counts(c, a, b):
    return {k: len(v) for k, v in free(c, a, b).items()}


def compare(n):
    return (
        f"Classic has {ROOMS['Classic'][4]} for up to two guests at 3000 rupees per night. "
        f"Deluxe has {ROOMS['Deluxe'][4]} for up to three at 4500. Both include breakfast, Wi-Fi and taxes. "
        f"Deluxe costs {1500 * n} rupees more for {n} night{'s' if n != 1 else ''}. Which would you prefer?"
    )


def valid(c, s, today):
    return (
        s["start"] >= str(today)
        and s["room"] in choices(c, s)
        and s["total"] == ROOMS[s["room"]][0] * s["nights"]
    )


def choices(c, s):
    available = free(c, s["start"], s["end"])
    return [
        cat
        for cat, (price, cap, *_) in ROOMS.items()
        if available[cat]
        and s.get("guests", 1) <= cap
        and price <= s.get("budget", 10**9)
    ]


def summary(s):
    return (
        f"{s['room']} for {s['guests']} guest{'s' if s['guests'] != 1 else ''}, "
        f"check-in {s['start']} and check-out {s['end']}. "
        f"{s['nights']} night{'s' if s['nights'] != 1 else ''} at {ROOMS[s['room']][0]} rupees. "
        f"Total {s['total']} rupees including taxes and breakfast."
    )


def accept_details(c, s, today, token, name, phone, age):
    if s.get("step") != "details" or s.get("token") != token:
        return (
            "This guest form has expired. Check the current booking before continuing."
        )
    if not valid(c, s, today):
        s.clear()
        return "The room is no longer available. Please ask for a fresh quote."
    s.pop("token")
    s.update(guest=name, phone_tail=phone[-4:], age=age, step="payment")
    return PAY


def choose_payment(s, method):
    s.update(payment=method, step="review")
    return (
        summary(s)
        + " Payment method: "
        + PAYMENTS[method]
        + ". Say confirm booking to reserve, or discard to cancel this draft."
    )


def confirm(c, s, owner, today):
    if s.get("step") != "review":
        return "There is no pending confirmation."
    if not valid(c, s, today):
        s.clear()
        return "Your dates or room are no longer available. No booking was made. Please check availability again."
    number = free(c, s["start"], s["end"])[s["room"]][0]
    ref = secrets.token_hex(4).upper()
    c.execute(
        """INSERT INTO stays(ref,owner,room,start,end,guests,total,number,payment,guest,phone_tail,age)
       VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            ref,
            owner,
            s["room"],
            s["start"],
            s["end"],
            s["guests"],
            s["total"],
            number,
            PAYMENTS[s["payment"]],
            s["guest"],
            s["phone_tail"],
            s["age"],
        ),
    )
    answer = (
        f"Your demo booking is confirmed. Your {s['room']} room number is {number}. "
        f"Reference {ref}. Check-in starts at 2 PM on {s['start']}. "
        f"Please bring a photo ID. {s['total']} rupees are due at the hotel."
    )
    s.clear()
    return answer


def sensitive(msg):
    plain = re.sub(
        r"\b(zero|one|two|three|four|five|six|seven|eight|nine)\b", "0", msg.lower()
    )
    return re.search(
        r"(?:\d[\s().+/-]*){9,}|\b(?:my name is|my phone number|aadhaar|aadhar|otp|cvv|pin|passport|password)\b|@|gsk_",
        re.sub(r"\b\d{4}-\d{2}-\d{2}\b", " ", plain),
    )


def handle(c, owner, s, t, today):
    """Return None for non-booking intents. Never ask the LLM to allocate a room."""

    def has(pattern):
        return re.search(r"\b(?:" + pattern + r")\b", t)

    step = s.get("step")
    if has("my room number|room number|my reservation number"):
        row = c.execute(
            "SELECT number,start,end FROM stays WHERE owner=? AND number IS NOT NULL ORDER BY rowid DESC LIMIT 1",
            (owner,),
        ).fetchone()
        return (
            f"Your last booking is room {row[0]}, from {row[1]} to {row[2]}."
            if row
            else "I have no room number for this session yet."
        )
    if has(
        "cancel|refund|cancellation|human|manager|staff|escalate|receptionist|status|my bookings|my tickets|modify my booking|change my booking|change my reservation"
    ):
        return None
    if step in ("payment", "review"):
        if has("upi|u p i|cash|credit card|card|pay at (?:the )?hotel"):
            if has("or|options|methods|what|which"):
                return PAY
            return choose_payment(
                s, "upi" if has("upi|u p i") else "card" if has("card") else "cash"
            )
        if step == "payment":
            return PAY
        if t in (
            "confirm",
            "confirm booking",
            "yes",
            "yes please",
            "yes confirm",
            "confirm my booking",
        ):
            return confirm(c, s, owner, today)
        return (
            "Say confirm booking, choose another payment method, or discard to restart."
        )
    if step == "details":
        return FORM + " Say discard to change the stay."
    if has(
        "service|breakfast|housekeeping|cleaning|towels?|pillows?|broken|clean my room|complaint|restaurant|airport|wifi|wi fi|parking|gym|pool"
    ) and not has("book|compare|difference|available"):
        return None
    if has("suite"):
        return "We offer only Classic and Deluxe. Would you like to compare them?"
    if has("check in time|check out time|what time|when can i check"):
        return None
    for i, w in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve".split()
    ):
        t = re.sub(r"\b" + w + r"\b", str(i), t)
    t = re.sub(r"\b(\d+) thousand\b", lambda m: str(int(m[1]) * 1000), t)
    t = t.replace("a night", "1 night").replace("a couple", "2 guests")
    dates = re.findall(r"\b\d{4}-\d{2}-\d{2}\b", t)
    duration = has(r"(\d+) (nights?|days?)")
    people = (
        has(r"(\d+) (?:guests?|adults?|people|persons?|members|of us)")
        or has(r"(?:family of|party of|we are) (\d+)")
        or has(r"for (\d+)(?! nights?| days?| rooms?| rupees| thousand)")
    )
    budget = has(r"(under|below|up to|within|budget) (?:of )?(?:rs )?(\d+)")
    category = next((k for k in ROOMS if has(k.lower())), None)
    compare_request = has(
        "compare|comparison|difference|differences|room types|rates|price|prices|versus|vs|cost|how much"
    ) or (has("classic") and has("deluxe"))
    advice = has("better|best|recommend|suggest|which room|which one|preferable") and (
        has("room|stay|nights?|days?|classic|deluxe|which one|which is better|family")
        or t in ("recommend", "recommend one")
    )
    count = has(
        "available|availability|vacant|vacancy|rooms left|how many rooms|room count|how many classic|how many deluxe"
    )
    intent = has(
        "book|reserve|booking|reservation|need a room|want a room|take it|take this|choose|cheapest|remove budget"
    )
    if has(
        "things to do|places to visit|itinerary|what should i pack|tourist|sightseeing|recommend places"
    ):
        return None
    if not (
        category
        or duration
        or people
        or budget
        or dates
        or count
        or intent
        or advice
        or (compare_request and has("rooms?|stay|rates|compare"))
        or has("tonight|today|tomorrow")
        and step
        or step
        and (
            t.isdigit()
            or t
            in (
                "yes",
                "yes please",
                "this room",
                "that room",
                "ok",
                "okay",
                "confirm",
                "confirm booking",
            )
        )
    ):
        return None
    s.pop("job", None)
    if has(
        r"[2-9] rooms|multiple rooms|children|kids|connecting rooms|per stay|total budget|whole stay"
    ):
        s.clear()
        return "I can book one room for up to three guests. Say human for larger groups, children or custom requests."
    if has(
        "monday|tuesday|wednesday|thursday|friday|saturday|sunday|january|february|march|april|may [0-9]+|june|july|august|september|october|november|december"
    ) or re.search(r"\d/\d", t):
        return "Please type your dates as YYYY-MM-DD to avoid a mix-up."
    if dates:
        try:
            start = dt.date.fromisoformat(dates[0])
            if len(dates) > 1:
                s["nights"] = (dt.date.fromisoformat(dates[1]) - start).days
        except ValueError:
            return "Please enter a valid date in YYYY-MM-DD format."
        s["start"] = str(start)
    elif has("today|tonight|tomorrow|right now|now"):
        s["start"] = add_days(
            today, 2 if "day after tomorrow" in t else int("tomorrow" in t)
        )
    if s.get("start") and not str(today) <= s["start"] <= add_days(today, 365):
        s.pop("start")
        return "When will you arrive? Choose today or a date within the next year."
    if t.isdigit() and step in ("nights", "guests"):
        s[step] = int(t)
    if duration:
        s["nights"] = int(duration[1])
    if people:
        s["guests"] = int(people[1])
    if budget:
        s["budget"] = int(budget[2]) - int(budget[1] in ("below", "under"))
    if has("remove budget"):
        s.pop("budget", None)
    if "nights" in s and not 1 <= s["nights"] <= 30:
        s.pop("nights")
        s["step"] = "nights"
        return "Please pick 1 to 30 nights."
    if "guests" in s and not 1 <= s["guests"] <= 3:
        s.pop("guests")
        s["step"] = "guests"
        return "One room fits up to three guests. Say human for a group booking or give a guest count from 1 to 3."
    n = s.get("nights", 1)
    a = s.get("start", str(today))
    b = add_days(a, n)
    s.setdefault("step", "explore")
    if has("total rooms|rooms in total|rooms do you have|rooms are there") and not has(
        "available|vacant|left"
    ):
        stock = dict(c.execute("SELECT category,count(*) FROM rooms GROUP BY category"))
        return f"We have {sum(stock.values())} rooms in total, {stock['Classic']} Classic and {stock['Deluxe']} Deluxe. Say check availability for current openings."
    if count and (not intent or has("how many")):
        v = counts(c, a, b)
        s["start"] = a
        return (
            f"From {a} to {b}, {v['Classic']} Classic and {v['Deluxe']} Deluxe rooms are available, "
            f"{sum(v.values())} in total. Would you like a comparison or a recommendation?"
        )
    if compare_request and not advice and not intent:
        return compare(n)
    if advice or has("cheapest"):
        s.pop("selected", None)
        s.pop("recommended", None)
        options = choices(c, dict(s, start=a, end=b))
        if not options:
            return "No room fits those dates, guest count and budget. Try another date or remove budget."
        spacious = has("space|spacious|comfort|comfortable|family|luxury") and not has(
            "cheap|cheapest|save|affordable"
        )
        pick = "Deluxe" if spacious and "Deluxe" in options else options[0]
        s["recommended"] = pick
        why = (
            "for extra space or a third guest"
            if pick == "Deluxe"
            else "for up to two guests at the lower rate"
        )
        if len(options) == 1:
            why = "as the available match for your stay"
        other = (
            " Deluxe offers extra space for three."
            if pick == "Classic" and "Deluxe" in options
            else ""
        )
        return (
            f"For {n} night{'s' if n != 1 else ''}, I recommend {pick} {why}. "
            f"It costs {ROOMS[pick][0] * n} rupees in total.{other} Which room should I book for you and your family?"
        )
    if category:
        s["selected"] = category
    if (
        not s.get("selected")
        and (
            intent or t in ("yes", "yes please", "this room", "that room", "ok", "okay")
        )
        and s.get("recommended")
    ):
        s["selected"] = s["recommended"]
    if not s.get("start"):
        s["step"] = "arrival"
        return "When will you arrive? Say today, tomorrow or type YYYY-MM-DD."
    if not s.get("nights"):
        s["step"] = "nights"
        return "How many nights will you stay? I count one day as one night for quotes."
    if not s.get("guests"):
        s["step"] = "guests"
        return "How many guests will stay in this room, including you?"
    s["end"] = b
    options = choices(c, s)
    if not options:
        s["step"] = "explore"
        return "No match for these dates, capacity and budget. Try another date or say remove budget."
    if s.get("selected") and s["selected"] not in options:
        s.pop("selected")
        s.pop("recommended", None)
        s["step"] = "select"
        return (
            "Your choice doesn't fit the guest count, budget or dates. Which room should I book? Available: "
            + " or ".join(options)
            + "."
        )
    if not s.get("selected"):
        pick = options[0]
        s["recommended"] = pick
        s["step"] = "select"
        return f"I recommend {pick} at {ROOMS[pick][0] * n} rupees for {n} nights. Say book this room, or choose {' or '.join(options)}."
    name = s["room"] = s["selected"]
    s.update(step="details", token=secrets.token_hex(12), total=ROOMS[name][0] * n)
    return summary(s) + " " + FORM