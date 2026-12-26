# Running Voice2Learn without internet

Sprint 3E, 25 December 2026. This replaces the Sprint 2.5 version.

**After setup, the whole learner path runs on one laptop without internet:** sign-in, lessons, reading aloud, voice, quiz, progress and sign-out. The internet is needed once, during setup.

## Set up once, with internet

From the project folder, in PowerShell:

```powershell
cd backend; python -m venv .venv
```

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-stt.txt
```

```powershell
cd ..\frontend; npm ci
```

Download the speech model. The app never does this by itself. It is Whisper `small`, about 464 MB:

```powershell
cd ..\backend; .\.venv\Scripts\python.exe -c "from faster_whisper import download_model; download_model('small')"
```

Check that Windows has an English voice: Settings, Time & language, Speech.

## Start the demo, without internet

```powershell
cd frontend; npm run build
```

```powershell
cd ..\backend; .\.venv\Scripts\python.exe -m app.tools.check_demo
```

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Then open `http://127.0.0.1:8000`. One server gives both the pages and the API. Build again only after the pages change. `check_demo` says so when the built pages are older than the source.

`check_demo` changes nothing and refuses every internet connection while it runs. It checks that cloud services are off, that the model loads and handles one second of silence, that the lessons are in the database, that the pages are built and that the port is free.

## What makes offline the default

| Path that could reach the internet | Now |
|---|---|
| Speech recognition | Faster-Whisper from the disk. `VOICE2LEARN_STT_PROVIDER=groq` and any Groq key are ignored unless `VOICE2LEARN_CLOUD_AI=true` |
| Assistant and lesson answers | Rules and word matching in local text. A Groq key is ignored in the same way |
| Ollama | Optional. Only an address on this computer, and only a model that runs on it. Models with names such as `gpt-oss:120b-cloud` are run by a company, so they count as cloud |
| First start | A missing model gives a clear message, and never a download |
| Reading aloud | Only voices installed on the computer. A browser voice that needs the internet is never used, even when there is no other. The sign-in page then says that answers will be written |
| Fonts, analytics, tracking | None |
| The built page | Its security policy lets the browser talk to its own server only |

The gate is in one place, `backend/app/core/config.py`. Before Sprint 3E, a Groq key left in `backend/.env` was enough to send every recording to Groq.

`GET /api/health` reports what is true now: which parts are configured, available on the disk, loaded, or unknown. It never starts a download, and never shows keys or folders.

## Word matching is not vector search

Lesson questions are answered by matching words in the local lesson text (SQLite FTS), with the source shown. There are no embeddings. When the lessons do not cover a question, the app says so.

## How it was tested

- **Browser:** every request to another computer is refused and recorded, in the normal tests and against the built app. A whole session, from the sign-in button to signing out, ran by voice. Attempts recorded: none.
- **Server:** the same journey runs with every outside connection and name lookup refused, while the settings hold an old cloud setup with fake keys. Attempts recorded: none.
- **Real model:** `check_demo` loaded the installed `small` model in 1.6 s on this laptop and handled one second of sound in 1.4 s, with the internet refused.

## Not tested

- A laptop with its network really switched off. Connections were refused inside the browser and the server.
- A new computer that has never had these packages.
- How a Windows voice sounds. The tests check which voice is chosen.
- Browsers other than Chrome.
