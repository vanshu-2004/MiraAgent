
// --------------------------------------------------
// 1. Basic application configuration
// --------------------------------------------------

const $ = id => document.getElementById(id);

const sayStatus = message => {
    $("status").textContent = message;
};

const owner = localStorage.miraOwner ||= crypto.randomUUID();

const synth = window.speechSynthesis;

const talk = $("talk");

const box = $("box");

let draft = {};

let formToken = "";

let last =
    "Welcome to Garden House, Jaipur. " +
    "I am Mira, your AI receptionist. " +
    "How can I help you today?";

let rec = null;

let serial = 0;

let busy = false;

let voices = [];

let utter;

let finishing = false;

let finishTimer;

let sessionStart = "";


// --------------------------------------------------
// 2. Voice animation
// --------------------------------------------------

for (let h of [8, 17, 26, 14, 31, 21, 12, 24, 16, 8]) {

    let i = document.createElement("i");

    i.style.height = h + "px";

    i.style.animationDelay = -h / 30 + "s";

    $("wave").append(i);
}


// --------------------------------------------------
// 3. Load available browser voices
// --------------------------------------------------

function menu() {

    let voiceSelect = $("voice");

    let oldVoice = voiceSelect.value;

    voices = (synth?.getVoices() || []).filter(
        voice => voice.lang.startsWith("en")
    );

    voiceSelect.replaceChildren(
        new Option("Browser default", "auto")
    );

    voices.forEach((voice, index) => {

        voiceSelect.add(
            new Option(voice.name, index)
        );

    });

    voiceSelect.value = oldVoice || "auto";

    if (!voiceSelect.value) {
        voiceSelect.value = "auto";
    }
}

menu();

if (synth) {

    synth.onvoiceschanged = menu;

}


// --------------------------------------------------
// 4. FastAPI communication
// --------------------------------------------------

async function api(path, msg = "", ref = "") {

    const response = await fetch("/api/" + path, {

        method: "POST",

        headers: {

            "Content-Type": "application/json"

        },

        body: JSON.stringify({

            owner: owner,

            msg: msg,

            ref: ref

        })

    });

    if (!response.ok) {

        throw new Error(
            "API request failed: " + response.status
        );

    }

    return response.json();

}


// --------------------------------------------------
// 5. Stop voice and microphone
// --------------------------------------------------

function stop() {

    serial++;

    synth?.cancel();

    cancelListening();

    $("wave").className = "";

}


// --------------------------------------------------
// 6. Convert text into speech
// --------------------------------------------------

function speak(text) {

    stop();

    const id = serial;

    if (!synth || !window.SpeechSynthesisUtterance) {

        sayStatus(
            "Speech output unavailable. Please use Chrome."
        );

        return;

    }

    $("wave").className = "active";

    sayStatus("Preparing voice...");

    let started = false;

    let failed = false;


    function done() {

        if (id === serial) {

            $("wave").className = "";

            sayStatus(
                "Ready. Tap Speak for your next question."
            );

        }

    }


    function audioFailed() {

        if (id !== serial || failed) {
            return;
        }

        failed = true;

        synth.cancel();

        $("wave").className = "";

        sayStatus(
            "Choose another voice, check volume and tap Replay."
        );

    }


    utter = new SpeechSynthesisUtterance(text);

    utter.lang = "en-IN";

    utter.rate = 0.95;

    utter.pitch = 1;

    utter.volume = 1;


    const selectedVoice =

        voices[$("voice").value]

        || voices.find(
            voice => voice.lang === "en-IN"
        )

        || voices[0];


    if (selectedVoice) {

        utter.voice = selectedVoice;

        utter.lang = selectedVoice.lang;

    }


    utter.onstart = () => {

        started = true;

        if (id === serial) {

            sayStatus("Mira is speaking...");

        }

    };


    utter.onend = () => {

        started = true;

        if (!failed) {

            done();

        }

    };


    utter.onerror = () => {

        started = true;

        audioFailed();

    };


    synth.resume();

    synth.speak(utter);


    setTimeout(() => {

        if (!started) {

            audioFailed();

        }

    }, 3500);

}


// --------------------------------------------------
// 7. Voice control buttons
// --------------------------------------------------

$("test").onclick = () => {

    speak(
        "Hello. I am Mira. Your voice test is working."
    );

};


$("repeat").onclick = () => {

    speak(last);

};


$("stop").onclick = () => {

    const listening = Boolean(rec);

    stop();

    sayStatus(

        listening

            ? "Review your text and press Send."

            : "Voice stopped."

    );

};


// --------------------------------------------------
// 8. Display customer and AI messages
// --------------------------------------------------

function bubble(message, who) {

    const p = document.createElement("div");

    p.className = "bubble " + who;

    p.textContent = message;

    $("chat").append(p);

    $("chat").scrollTop = $("chat").scrollHeight;

}


// Initial welcome message

bubble(last, "bot");


// --------------------------------------------------
// 9. Load hotel dashboard
// --------------------------------------------------

async function desk(msg = "", ref = "") {

    try {

        const data = await api(
            "desk",
            msg,
            ref
        );


        $("mode").textContent =

            data.mode + " · Demo";


        // Update room availability

        $("stockDay").textContent =

            "Available tonight · " +

            data.tonight +

            " (India)";


        $("classicCount").textContent =

            data.stock.Classic;


        $("deluxeCount").textContent =

            data.stock.Deluxe;


        $("totalCount").textContent =

            data.stock.Classic +

            data.stock.Deluxe;


        // Display booking options

        showDraft(data.draft);


        const deskElement = $("desk");

        deskElement.replaceChildren();


        // Create dashboard item

        function item(title, note) {

            const container = document.createElement("div");

            container.className = "item";

            container.textContent = title;

            const description = document.createElement("div");

            description.textContent = note;

            container.append(description);

            deskElement.append(container);

            return container;

        }


        if (

            !data.jobs.length &&

            !data.stays.length

        ) {

            item(

                "No activity yet",

                "Your confirmed bookings and service requests " +
                "will appear here."

            );

        }


        // ------------------------------------------
        // Display housekeeping requests
        // ------------------------------------------

        for (let [r, k, n, s, due] of data.jobs) {

            let card = item(

                k + " · " + r,

                n

            );

            const statusSelect = document.createElement(
                "select"
            );

            for (let option of [

                "Open",

                "In progress",

                "Resolved"

            ]) {

                statusSelect.add(

                    new Option(option, option)

                );

            }


            statusSelect.value = s;

            statusSelect.onchange = () => {

                desk(
                    statusSelect.value,
                    r
                );

            };

            card.append(statusSelect);


            // Housekeeping arrival estimate

            if (

                k === "Housekeeping" &&

                s !== "Resolved"

            ) {

                const eta = document.createElement(
                    "select"
                );

                eta.setAttribute(

                    "aria-label",

                    "Housekeeping arrival estimate"

                );

                eta.add(

                    new Option(
                        "Set arrival estimate",
                        ""
                    )

                );


                for (let minutes of [10, 20, 30, 60]) {

                    eta.add(

                        new Option(

                            "In " + minutes + " minutes",

                            "ETA " + minutes

                        )

                    );

                }


                eta.add(

                    new Option(

                        "Clear estimate",

                        "Clear ETA"

                    )

                );


                eta.onchange = () => {

                    if (eta.value) {

                        desk(eta.value, r);

                    }

                };


                card.append(eta);


                if (due) {

                    const when = document.createElement(
                        "div"
                    );

                    when.textContent =

                        due * 1000 > Date.now()

                            ? "Expected around " +

                            new Date(
                                due * 1000
                            ).toLocaleTimeString(

                                [],

                                {

                                    hour: "2-digit",

                                    minute: "2-digit"

                                }

                            )

                            : "Estimate expired";


                    card.append(when);

                }

            }

        }


        // ------------------------------------------
        // Display confirmed room bookings
        // ------------------------------------------

        for (

            let [

                reference,

                category,

                arrival,

                departure,

                guests,

                price,

                roomNumber,

                payment

            ]

            of data.stays

        ) {

            const card = item(

                category +

                " · Room " +

                (roomNumber || "Pending") +

                " · " +

                reference,

                arrival +

                " → " +

                departure +

                " · " +

                guests +

                " guests · ₹" +

                price +

                " · " +

                (payment || "At desk") +

                " · Unpaid"

            );


            const button = document.createElement(
                "button"
            );

            button.textContent = "View Booking";

            button.type = "button";


            button.onclick = () => {

                send(
                    "Booking reference " + reference
                );

            };


            card.append(button);

        }


    } catch (error) {

        console.error(error);

        sayStatus(
            "Dashboard unavailable. Check your Python server."
        );

    }

}


// --------------------------------------------------
// 10. Display booking workflow
// --------------------------------------------------

function showDraft(next) {

    draft = next || {};

    const form = $("guest");

    form.hidden = draft.step !== "details";


    if (formToken !== draft.token) {

        form.reset();

        $("guestError").textContent = "";

        formToken = draft.token;


        if (formToken) {

            form.scrollIntoView({

                block: "nearest",

                behavior: "smooth"

            });

        }

    }


    // Display reservation quotation

    if (formToken) {

        $("quote").textContent =

            draft.room +

            " Room · ₹" +

            draft.total +

            " · " +

            draft.start +

            " to " +

            draft.end;

    }


    // Dynamic conversation buttons

    const actions = {

        explore: [

            "Book this room",

            "Classic",

            "Deluxe"

        ],

        select: [

            "Book this room",

            "Classic",

            "Deluxe"

        ],

        arrival: [

            "Today",

            "Tomorrow"

        ],

        nights: [

            "1 night",

            "2 nights",

            "3 nights"

        ],

        guests: [

            "1 guest",

            "2 guests",

            "3 guests"

        ],

        payment: [

            "Cash at check-in",

            "UPI",

            "Credit card"

        ],

        review: [

            "Confirm booking",

            "Discard"

        ]

    };


    const options = $("choices");

    options.replaceChildren();


    if (

        ["payment", "review"].includes(
            draft.step
        )

    ) {

        const label = document.createElement(
            "small"
        );

        label.textContent =

            draft.room +

            " Room · " +

            draft.guests +

            " guests · ₹" +

            draft.total +

            " · " +

            draft.start +

            " to " +

            draft.end +

            (

                draft.payment

                    ? " · " + draft.payment.toUpperCase()

                    : ""

            );


        options.append(label);

    }


    for (

        const name of (

            actions[draft.step] || []

        )

    ) {

        const button = document.createElement(
            "button"
        );

        button.type = "button";

        button.textContent = name;


        button.onclick = () => {

            send(name);

        };


        options.append(button);

    }

}


// --------------------------------------------------
// 11. Fill sample guest details
// --------------------------------------------------

$("sample").onclick = () => {

    $("guestName").value = "Asha Rao";

    $("phone").value = "0000000000";

    $("age").value = "32";

    $("identity").value = "Aadhaar";

};


// --------------------------------------------------
// 12. Cancel booking draft
// --------------------------------------------------

$("cancelDraft").onclick = () => {

    send("discard");

};


// --------------------------------------------------
// 13. Submit guest registration
// --------------------------------------------------

$("guest").onsubmit = async event => {

    event.preventDefault();

    if (busy || !formToken) {

        return;

    }

    busy = true;

    stop();

    $("guestError").textContent = "";


    try {

        const response = await fetch(

            "/api/guest",

            {

                method: "POST",

                headers: {

                    "Content-Type": "application/json"

                },

                body: JSON.stringify({

                    owner: owner,

                    token: formToken,

                    name: $("guestName").value.trim(),

                    phone: $("phone").value,

                    age: Number($("age").value)

                })

            }

        );


        if (!response.ok) {

            throw new Error(
                "Guest registration failed"
            );

        }


        const reply = await response.json();

        last = reply.answer;

        bubble(last, "bot");

        await desk();


        if ($("read").checked) {

            speak(last);

        }

        else {

            sayStatus(
                "Choose your payment method."
            );

        }

    }

    catch (error) {

        console.error(error);

        $("guestError").textContent =

            "Check the guest name, 10-digit mobile " +

            "number and adult age. Refresh if required.";

    }

    finally {

        busy = false;

    }

};


// --------------------------------------------------
// 14. Send customer message
// --------------------------------------------------

async function send(msg) {

    msg = msg.trim();

    if (busy || !msg) {

        return;

    }


    // Avoid sending sensitive information through chat

    const cleanedMessage = msg.replace(

        /\b\d{4}-\d{2}-\d{2}\b/g,

        ""

    );


    if (

        /(?:\d[\s().+/-]*){9,}|@|\b(?:otp|cvv|password|aadhaar|aadhar|passport)\b|gsk_/i.test(
            cleanedMessage
        )

    ) {

        $("box").value = "";

        sayStatus(

            "Keep private numbers out of chat. " +

            "Use sample details in the guest form."

        );

        return;

    }


    if (

        draft.step === "details" &&

        !/^(discard|cancel|reset|no|start over|emergency|fire|status|human)$/i.test(
            msg
        )

    ) {

        $("box").value = "";

        sayStatus(
            "Please complete the guest registration form."
        );

        return;

    }


    busy = true;

    stop();

    $("box").value = "";

    bubble(msg, "mine");

    sayStatus("Mira is checking...");


    try {

        const reply = await api(

            "chat",

            msg

        );

        last = reply.answer;


        bubble(

            reply.source + "\n" + last,

            "bot"

        );


        // Refresh availability after every conversation

        await desk();


        if ($("read").checked) {

            speak(last);

        }

        else {

            sayStatus(

                "Voice is off. Use Replay to listen."

            );

        }

    }

    catch (error) {

        console.error(error);

        sayStatus(

            "Request failed. Check the Python server " +

            "and verify booking status before retrying."

        );

    }

    finally {

        busy = false;

    }

}


// --------------------------------------------------
// 15. Reset microphone
// --------------------------------------------------

function resetMic() {

    clearTimeout(finishTimer);

    rec = null;

    finishing = false;

    box.readOnly = false;

    talk.disabled = false;

    talk.textContent = "🎤 Speak";

    talk.setAttribute(
        "aria-pressed",
        "false"
    );

    $("wave").className = "";

}


// --------------------------------------------------
// 16. Cancel microphone listening
// --------------------------------------------------

function cancelListening() {

    const current = rec;

    resetMic();

    if (current) {

        current.abort();

    }

}


// --------------------------------------------------
// 17. Submit recognized speech
// --------------------------------------------------

function submitText() {

    const text = box.value.trim();

    if (!text) {

        sayStatus(

            "No speech heard. Tap Speak to try again."

        );

        return;

    }

    if (text.length > 350) {

        sayStatus(

            "Please shorten your message to 350 characters."

        );

        return;

    }

    send(text);

}


// --------------------------------------------------
// 18. Finish listening to complete sentence
// --------------------------------------------------

function finishListening() {

    if (!rec || finishing) {

        return;

    }

    finishing = true;

    talk.disabled = true;

    sayStatus("Finishing your sentence...");

    const current = rec;


    finishTimer = setTimeout(() => {

        if (current !== rec) {

            return;

        }

        cancelListening();

        sayStatus(

            "Microphone timed out. " +

            "Review your text and press Send."

        );

    }, 5000);


    try {

        current.stop();

    }

    catch {

        resetMic();

        sayStatus(
            "Review your text and press Send."
        );

    }

}


// --------------------------------------------------
// 19. Start continuous speech recognition
// --------------------------------------------------

function startListening() {

    if (busy) {

        return;

    }

    stop();


    const Recognition =

        window.SpeechRecognition

        || window.webkitSpeechRecognition;


    if (!Recognition) {

        sayStatus(

            "Speech recognition unavailable. " +

            "Please use Chrome or type your question."

        );

        return;

    }


    const current = new Recognition();

    rec = current;


    // Indian English

    current.lang = "en-IN";


    // Capture complete sentences

    current.continuous = true;

    current.interimResults = true;

    current.maxAlternatives = 1;


    sessionStart = box.value.trim();

    box.readOnly = true;

    talk.textContent = "Done & Send";

    talk.setAttribute(
        "aria-pressed",
        "true"
    );

    sayStatus("Starting microphone...");


    current.onstart = () => {

        if (

            rec !== current ||

            finishing

        ) {

            return;

        }

        $("wave").className = "active";

        sayStatus(

            "Listening... Speak your complete sentence, " +

            "then tap Done & Send."

        );

    };


    current.onresult = event => {

        if (rec !== current) {

            return;

        }


        const parts = [sessionStart];


        // Combine all recognized speech segments

        for (

            let i = 0;

            i < event.results.length;

            i++

        ) {

            const transcript =

                event.results[i][0].transcript.trim();


            parts.push(transcript);

        }


        box.value = parts.filter(Boolean).join(" ");

        box.scrollLeft = box.scrollWidth;

    };


    current.onerror = event => {

        if (rec !== current) {

            return;

        }

        resetMic();


        sayStatus(

            "Microphone error: " +

            event.error +

            ". Check permission and internet connection."

        );

    };


    current.onend = () => {

        if (rec !== current) {

            return;

        }

        const requested = finishing;

        resetMic();


        if (requested) {

            submitText();

        }

        else {

            sayStatus(

                "Listening paused. Tap Speak to continue " +

                "or press Send to submit."

            );

        }

    };


    try {

        current.start();

    }

    catch {

        resetMic();

        sayStatus(

            "Could not start microphone. " +

            "Check browser permissions."

        );

    }

}


// --------------------------------------------------
// 20. Connect microphone button
// --------------------------------------------------

talk.onclick = () => {

    if (rec) {

        finishListening();

    }

    else {

        startListening();

    }

};


// --------------------------------------------------
// 21. Submit typed messages
// --------------------------------------------------

$("chatForm").onsubmit = event => {

    event.preventDefault();

    if (rec) {

        finishListening();

    }

    else {

        submitText();

    }

};


// --------------------------------------------------
// 22. Quick question buttons
// --------------------------------------------------

$("quick").onclick = event => {

    if (rec) {

        sayStatus(

            "Finish speaking before using a shortcut."

        );

        return;

    }


    if (event.target.tagName === "BUTTON") {

        send(
            event.target.textContent.trim()
        );

    }

};


// --------------------------------------------------
// 23. Refresh hotel dashboard
// --------------------------------------------------

$("refresh").onclick = () => {

    desk();

};


// --------------------------------------------------
// 24. Initialize application
// --------------------------------------------------

desk();

sayStatus(
    "Tap Speak, then Done & Send after your full question."
);