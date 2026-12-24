# Privacy audit

Sprint 2.5, 23 December 2026. Checked with synthetic learners and temporary databases. No real learner record, recording or `.env` file was opened.

## Result

With local settings, what a learner says, answers or is called no longer appears in the server output or the browser console. One setting needs checking by the owner: **a Groq key in `backend/.env` sends some speech text to Groq even when speech recognition is local.** See [Check your own settings](#check-your-own-settings).

## Found and fixed

| Where | What leaked | Now |
|---|---|---|
| `backend/app/api/routes/voice.py` | Every transcript, every command and every spoken reply, printed for each request | One log line with audio length and outcome, no words. Off by default |
| `backend/app/api/routes/agent.py` | The learner's request and the app's answer | Status only |
| `backend/app/qa/assistant.py`, `voice/understanding.py` | Unanswered questions, and the question on screen | Removed |
| `backend/app/qa/groq.py`, `agent/runtime.py`, `stt/provider.py` | Error messages from a provider, which can quote the request | Type of error only |
| `frontend/src/components/voice/VoiceStatusBar.tsx` | Transcript, command and assistant reply in the browser console | Removed |
| The same file, development builds | Command name. `SELECT_OPTION_B` is the learner's answer | Timing only |
| `frontend/src/speech.ts` | The voice picker preferred cloud voices such as Google's. Each spoken sentence went to that service, including "I heard: …" with the learner's words | A voice on the computer is always preferred |
| `frontend/src/styles.css` | Every page load told Google Fonts that this computer was using the app | The import is removed |

The new tests were also run on the Sprint 2 server code, where they fail. They look for a synthetic nickname, PIN, session token, spoken sentence and quiz answer in everything the server prints at its most detailed level, and in the whole browser console.

## Diagnostics that remain

`VOICE2LEARN_LOG_LEVEL=INFO` turns on one line per voice request:

```
INFO: speech_transcribed audio_seconds=1.5 model=small
INFO: speech_interpreted intent=quiz_answer has_command=False confidence=0.80
```

There is deliberately no setting that logs words. To see what was heard, use the message on the quiz screen, or the Network tab of your own browser.

Development builds of the frontend also print timings, such as `[voice] recording-stop {elapsedMs: 1830}`. Production builds print none.

The web server's own access log contains addresses such as `/api/progress/<learner id>`. The id is random and has no name in it, but it can be matched to a learner by someone who also has the database.

## What is stored

| Place | Content | Removed when |
|---|---|---|
| Temporary audio file | One recording, while it is transcribed | Straight afterwards, also after an error |
| SQLite database | Nickname, PIN hash, grade band, progress, and the answer submitted to each question | Not automatically |
| Browser: `v2l-learner`, `voice2learn_auth_token` | Learner profile and session | Sign out, or the session ends |
| Browser: `v2l-pace-<random id>` | Up to 10 pause lengths and the extra-time choice | "Forget My Pauses" clears the lengths |
| Browser: microphone level, contrast, speech rate | Settings of the device, not a person | Kept |

No audio, transcript or voiceprint is stored.

## Shared computers

Checked in a real browser with two synthetic learners:

- **Sign out:** profile and token are gone, the name field is empty, and the microphone is closed. Nothing is sent afterwards, even if a transcription was running.
- **Next learner:** gets their own session, starts on the dashboard, and does not get the previous learner's pauses or extra-time setting.
- **Expired session:** token and profile are removed. The nickname stays on the sign-in form of that open page so the same learner can carry on. Reloading clears it.

## Check your own settings

`.env` was not read, so this is the owner's check. From `backend`, this prints the choices without printing any key:

```powershell
.\.venv\Scripts\python.exe -c "from app.core.config import get_settings; s=get_settings(); print('speech:', s.stt_provider, '| Groq key set:', bool(s.groq_api_key), '| Ollama:', s.ollama_model)"
```

- `speech: groq` sends recordings to Groq.
- `Groq key set: True` sends questions, and speech the app could not match, to Groq. This happens even with `speech: local`.
- For a fully local app, expect `speech: local | Groq key set: False`.

## Remaining risks

1. **Signing out does not cancel the token on the server.** The browser deletes it, but a copy made earlier works for up to 30 days, or until the PIN changes.
2. **There is no way to delete a learner's record in the app**, and no retention limit.
3. **The database is not encrypted.** Anyone with access to the computer's files can read nicknames and answers.
4. **On a computer with no English voice of its own**, the app falls back to a cloud voice so that it is not silent. Installing a Windows English voice avoids this.
5. **Old logs.** Terminal output saved before this sprint may contain transcripts. Delete it if it was ever redirected to a file.
6. A real deployment with children also needs consent, a privacy notice and an institutional decision about retention. This audit covers the software only.
