# Technology choices

| Layer | Technology | What it does | Source |
| --- | --- | --- | --- |
| Interface | React, TypeScript, React Router | Renders learning screens, keeps the voice controls available during navigation and handles page addresses. | [App.tsx](https://github.com/pranav-0406/Voice2Learn/blob/22efbad2bb760904ffc19b1203aae1cd3e512a41/frontend/src/App.tsx) |
| Presentation | CSS, Lucide React | Styles responsive layouts, high contrast and controls. | [Styles](https://github.com/pranav-0406/Voice2Learn/blob/22efbad2bb760904ffc19b1203aae1cd3e512a41/frontend/src/styles.css) |
| Voice input | Browser MediaDevices and Web Audio | Requests permission, samples sound levels and packages each turn as mono WAV audio. | [Microphone](https://github.com/pranav-0406/Voice2Learn/blob/22efbad2bb760904ffc19b1203aae1cd3e512a41/frontend/src/voice/microphone.ts) |
| Recognition | Faster-Whisper | Transcribes a turn with model files on disk. The default is Whisper small with 8-bit CPU inference. | [Provider](https://github.com/pranav-0406/Voice2Learn/blob/22efbad2bb760904ffc19b1203aae1cd3e512a41/backend/app/stt/provider.py) |
| Command handling | Python and TypeScript rules | Interpret requests using the active screen, answer choices and pending confirmations. | [Meaning](https://github.com/pranav-0406/Voice2Learn/blob/22efbad2bb760904ffc19b1203aae1cd3e512a41/backend/app/voice/meaning.py) and [quiz choices](https://github.com/pranav-0406/Voice2Learn/blob/22efbad2bb760904ffc19b1203aae1cd3e512a41/frontend/src/voice/quizAnswer.ts) |
| Curriculum answers | Python text matching | Scores curriculum words, applies context and returns a stored summary or key point with source information. | [Retriever](https://github.com/pranav-0406/Voice2Learn/blob/22efbad2bb760904ffc19b1203aae1cd3e512a41/backend/app/qa/retriever.py) and [assistant](https://github.com/pranav-0406/Voice2Learn/blob/22efbad2bb760904ffc19b1203aae1cd3e512a41/backend/app/qa/assistant.py) |
| Reading | Browser speech synthesis | Reads prompts, lessons and feedback with an installed English voice. | [Speech](https://github.com/pranav-0406/Voice2Learn/blob/22efbad2bb760904ffc19b1203aae1cd3e512a41/frontend/src/speech.ts) |
| Service | Python, FastAPI, Pydantic, Uvicorn | Validates requests and serves the API and built pages from one address. | [Server](https://github.com/pranav-0406/Voice2Learn/blob/22efbad2bb760904ffc19b1203aae1cd3e512a41/backend/app/main.py) |
| Storage | SQLite and browser storage | Stores curriculum, profiles, attempts and bookmarks on the server. The browser keeps session and device preferences. | [Database](https://github.com/pranav-0406/Voice2Learn/blob/22efbad2bb760904ffc19b1203aae1cd3e512a41/backend/app/db/database.py) |

Vite builds the browser files. Developers use pytest for backend checks and Playwright for browser journeys. These checks provide different evidence from a learner speaking into a physical microphone.
