# Technology choices

| Layer | Technology | What it does | Source |
| --- | --- | --- | --- |
| Interface | React, TypeScript, React Router | Renders learning screens, keeps the voice controls available during navigation and handles page addresses. | [App.tsx](../frontend/src/App.tsx) |
| Presentation | CSS, Lucide React | Styles responsive layouts, high contrast and controls. | [Styles](../frontend/src/styles.css) |
| Voice input | Browser MediaDevices and Web Audio | Requests permission, samples sound levels and packages each turn as mono WAV audio. | [Microphone](../frontend/src/voice/microphone.ts) |
| Recognition | Faster-Whisper | Transcribes a turn with model files on disk. The default is Whisper small with 8-bit CPU inference. | [Provider](../backend/app/stt/provider.py) |
| Command handling | Python and TypeScript rules | Interpret requests using the active screen, answer choices and pending confirmations. | [Meaning](../backend/app/voice/meaning.py) and [quiz choices](../frontend/src/voice/quizAnswer.ts) |
| Curriculum answers | Python text matching | Scores curriculum words, applies context and returns a stored summary or key point with source information. | [Retriever](../backend/app/qa/retriever.py) and [assistant](../backend/app/qa/assistant.py) |
| Reading | Browser speech synthesis | Reads prompts, lessons and feedback with an installed English voice. | [Speech](../frontend/src/speech.ts) |
| Service | Python, FastAPI, Pydantic, Uvicorn | Validates requests and serves the API and built pages from one address. | [Server](../backend/app/main.py) |
| Storage | SQLite and browser storage | Stores curriculum, profiles, attempts and bookmarks on the server. The browser keeps session and device preferences. | [Database](../backend/app/db/database.py) |

Vite builds the browser files. Developers use pytest for backend checks and Playwright for browser journeys. These checks provide different evidence from a learner speaking into a physical microphone.
