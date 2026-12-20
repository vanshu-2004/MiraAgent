# Mira | Hotel voice receptionist

A single FastAPI service runs a browser voice interface and a staff simulator for a fictional hotel in Jaipur. The guest can ask questions, request cleaning, compare rooms and confirm demo reservations. No Pinecone account or frontend build step is needed.

## Windows setup

1. Extract the ZIP to a writable folder. Open the folder containing app.py. Use Python 3.10 or newer. Python 3.12 is a good choice.
2. Double-click **setup.bat** once. It creates a local .venv directory and uses that interpreter to install requirements.txt. Internet is needed for installation. Wait for “Setup complete”.
3. Open the existing **.env** in VS Code or run `notepad .env` from Command Prompt inside the project folder. Obtain a key from https://console.groq.com/keys. Paste the value after GROQ_API_KEY= and save. Keep the model line. Do not rename it to .env.txt. A blank key enables local features only.
4. Double-click **run.bat**. Keep the terminal open and visit http://127.0.0.1:8000 in Chrome. Use Ctrl+C to stop. Restart after changing .env or hotel.json. An existing system environment variable takes precedence over .env.
5. Click **Test voice**, then **Speak** and allow microphone access. Tap Speak once per question. If speech fails try the Windows fallback voice or type a message. Microphone recognition can require network access. Replay repeats the last reply.

## Equivalent commands in Windows Command Prompt

Run these inside the extracted folder if you prefer manual setup. Skip these if you have already used the batch files.

```bat
python -m venv .venv
.venv\Scripts\activate.bat
python -m pip install -r requirements.txt
notepad .env
python -m uvicorn app:app --reload
```

If Python is missing from PATH, try py -3 instead of python for the first command. In VS Code select .venv\Scripts\python.exe as the interpreter. If FastAPI is missing, run setup.bat again. To check the exact interpreter and imports, run
```bat
.venv\Scripts\python.exe -c "import sys,fastapi;print(sys.executable,fastapi.__version__)"
```

## How the code works

- **frontend/index.html**, **style.css** and **app.js** implement the UI. The speech recognizer puts a transcript through the same send function as typed questions. Speech synthesis reads the answer aloud. Only the frontend directory is served as static files.
- **app.py** loads .env, creates the database on startup, validates API requests and connects the browser to Python. Open /docs for the FastAPI explorer. GET /api/health reports whether a key is configured. It does not validate the key.
- **mira.py** reads hotel.json, handles room and service requests, and stores drafts, reservations, staff tickets and estimates in SQLite. A booking quote checks capacity, dates and budget. Confirmation checks the inventory again in a write transaction. Editing ROOMS changes the nightly price, guest limit and available stock in that order. Edit SAMPLES alongside hotel.json to add a new FAQ topic.
- **concierge.py** sends general questions and hotel FAQ facts to Groq via the chat completions API. The general model sees the current question only. It has no tools to alter the database. General advice can be inaccurate. Hotel operations use local records. Short phrases and overlapping intents can be misclassified. For a general travel question that matched a local keyword, say “Ask Mira” before the full question.
- **.env** is local configuration. **.venv** is the local Python environment. It is created on each computer because its executables and paths depend on the machine. Neither belongs in Git. Keep .env.example empty of credentials.

## Rehearse the demo

1. Ask “What should I pack for Jaipur?” A reply labelled “Groq • generated answer” verifies that a model answered. A 401 means check the key. A 429 means check rate limits. If the model is unavailable choose an accessible chat model in .env and restart.
2. Ask “When will the housekeeper come to clean my room?” With no active cleaning ticket, say “Yes” and “Confirm”. In the staff view set the cleaning ticket arrival estimate to 20 minutes. Ask again. Mira reports the remaining estimate. Without staff input it cannot promise a time.
3. Say “Book a room tomorrow for two nights”. Then “Three guests under five thousand rupees”. With fresh inventory the Deluxe room is Rs 9,000. Say “Make it three nights” and check the updated total of Rs 13,500. Say “Confirm” to save it or “Discard” to clear the draft.
4. Run `.venv\Scripts\python.exe -m unittest -v` in CMD. Tests use temporary databases and simulate Groq responses. To understand the code, follow test_api.py from the incoming question through to the staff update.

## Limits and privacy

This is an English push-to-talk demo for one computer. It has no live hotel integration, payment processing, staff authentication or real dispatch. Use fictitious details. Speech recognition may send audio to an external provider. Groq receives the general question and hotel FAQ text and may charge for use. Do not enter credentials into chat. Do not expose the app to the public.

A new demo.sqlite3 is created on first launch. This app uses port 8000 and starts a separate browser session from the older prototype. The original project is unchanged. For sharing, use a clean source ZIP with an empty .env. Never include your real key, demo database or .venv directory.
