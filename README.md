# Voice2Learn

Voice2Learn is a voice-first adaptive learning assistant for children with mobility challenges.

[User manual](docs/MANUAL.md) · [Offline installation](docs/OFFLINE_READINESS.md) · [Architecture](docs/PROJECT_TECHNICAL_SPECIFICATION.md) · [Hosting](docs/HOSTING.md)

## How it works

Students can listen to Class 6 lessons, practise questions and check progress in English. The React and TypeScript interface captures speech through Web Audio. A FastAPI server runs Faster-Whisper locally, matches requests to the current screen and reads curriculum material from SQLite. The browser reads responses with an installed English voice.

For a complete session, follow the offline installation guide above. The following commands start the API for development.

## Backend setup (Windows PowerShell)

From the project root, create and activate a virtual environment:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Install the lightweight backend and test dependencies, then start the local API:

```powershell
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```

The backend is available at `http://localhost:8000`; check readiness at
`http://localhost:8000/api/health` and open the interactive API documentation at
`http://localhost:8000/docs`.

Run the automated backend checks from `backend` with:

```powershell
python -m pytest tests
```

To override the permitted development frontend origins, set a comma-separated
`VOICE2LEARN_CORS_ORIGINS` environment variable. The default permits the Vite
development servers at `http://localhost:5173` and `http://127.0.0.1:5173`.

SQLite is initialized and seeded with the Class 6 curriculum when the server
starts. By default the local database is `backend/data/voice2learn.sqlite3`.
Set `VOICE2LEARN_DATABASE_PATH` before starting the server to use a different
database file.

## Optional local speech-to-text

The server starts without loading a speech model. To enable local transcription,
install the optional provider after confirming that it supports your Python and
hardware setup:

```powershell
python -m pip install -r requirements-stt.txt
```

The defaults use the `small` model on CPU with `int8` compute. Configure
`VOICE2LEARN_STT_MODEL`, `VOICE2LEARN_STT_DEVICE`,
`VOICE2LEARN_STT_COMPUTE_TYPE`, and `VOICE2LEARN_STT_MAX_UPLOAD_BYTES` in your
environment. CUDA is optional and must be tested on the actual Windows machine;
the backend does not claim GPU support until the provider loads successfully.

With the server running and a short local WAV file available, test transcription:

```powershell
curl.exe -X POST http://localhost:8000/api/voice/transcribe -F "audio=@C:\path\to\sample.wav;type=audio/wav"
```

To compare model/device latency on the same recordings without printing transcript
content, run the reproducible benchmark from `backend`:

```powershell
python tools/benchmark_stt.py C:\path\to\sample.wav --warmup 1 --runs 3
```

It reports cold model-load time and warm transcription time for `tiny`, `base`,
and `small` on CPU and CUDA. A device/model marked unavailable must not be
treated as a performance result.

## Voice requests

The interpreter checks phrasing, negation and the current screen. A lesson question uses word matching against the stored curriculum. If there is too little evidence, the app asks for clarification or explains the available subjects. See [Technology choices](docs/TECHNOLOGY_DECISIONS.md).
