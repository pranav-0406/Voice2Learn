# Sprint 3F: a stable build for the first microphone test

26 December 2026, branch `feat/hands-free-offline-journey`. Three read-only reviews of older code gave the leads. Each was reproduced on the current code before it was changed.

**Real microphone testing is still to be done.** Every result below uses typed sentences, scripted transcripts or tones. None of it shows how well the app hears a child, an Indian accent or a noisy room.

## What changed

| Fault | Now |
|---|---|
| A "yes" submitted after a question, a hint, a scroll or a cut-off readback | "Yes" counts only as the first thing heard after the whole choice was read. Anything else reads the choice again. |
| "Yes. No, wait." submitted the answer, and signed the learner out | Anything after a yes that takes it back asks again. |
| "No, wait" said while the yes was still being checked was too late | The app notices that the learner has begun to speak again and does not submit. |
| "Your answer was not saved" when nobody knew | The app says that it is still sending, that it cannot find the answer yet, or that the server refused it. "Try again" looks for the answer and never sends it twice. |
| "Cancelled" while an answer was already sent | The app says that it cannot cancel it. |
| A failed bookmark lookup opened lesson one and saved that as the learner's place | Nothing opens. "Try again" repeats the request. |
| The microphone was given up after one retry, and a repeated failure was silent | Four retries over about 15 seconds, then voice turns off with a reason. Every failure is spoken. |
| "The teacher said go back", "the quiz can wait", "open maths, forget it" moved the page | A move needs a request for it. Reports, plans, quotes and withdrawn requests do nothing. |
| "Show my sister's marks" opened the learner's own progress | The app says that it can only show the learner's own progress. |
| The freezing question said that particles of water arrange more closely | They stop moving around freely. Ice takes up more space than water ([USGS](https://www.usgs.gov/water-science-school/science/water-density)). Older databases are corrected when they are opened. |

The rule for "yes" is in `frontend/src/voice/readback.ts`. It costs one extra question now and then. A sent answer cannot be taken back, so that is the smaller cost. If speech output fails twice in a row, the words on the screen count as read. Otherwise a learner who cannot press the button could never submit.

Commit `ade2f67` adds the reading interface, read-only curriculum tools ([MCP.md](MCP.md)) and the [microphone walk-through](MIC_CHECK.md).

## Checks

| Check | Result |
|---|---|
| Backend tests, temporary databases | 1149 passed. An earlier run had one failure from the signing key fault under "Still open". |
| Browser tests with scripted transcripts, full run at `b7a7bd7` | 444 passed, 2 failed, 4 skipped. One failure was the old rule for "yes" in a test. The other was a real wording fault. Both are fixed. |
| Quiz, retry and lifecycle browser tests after that fix | 75 passed. The whole browser suite was not run again. |
| The 4 skipped tests, run separately: local Whisper with two generated Windows voices | 4 passed |
| Built app on one address | 5 passed |
| Type check and lint | Clean |
| Key rules removed in a separate copy | The matching tests fail for the yes check, the readback, the mention check, the lookup, the repeated error and the database correction |
| Curriculum tools for developers | Reviewed here and tested by their author. Not run again, because the `mcp` package is not installed in this environment. |

The interface text was checked by hand. No design tool was used, because the styles belong to another change.

## Start a build for a test

A new database and no cloud services. Build once from `frontend`:

```powershell
$env:VITE_API_BASE_URL=''; npm run build
```

Then, from `backend`:

```powershell
$env:VOICE2LEARN_DATABASE_PATH="$env:TEMP\v2l-mic-test\test.sqlite3"; $env:VOICE2LEARN_CLOUD_AI='false'; $env:VOICE2LEARN_STT_PROVIDER='local'; $env:VOICE2LEARN_WEB_FOLDER='..\frontend\dist'; .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8020
```

Open <http://localhost:8020> and follow [MIC_CHECK.md](MIC_CHECK.md). Close that terminal afterwards.

## Still open

- A separate "no, wait" that starts within about 0.2 seconds of the submission is too late.
- After a reload, or after the tab was hidden, voice stays off until someone presses Start. This follows the rule that the microphone never opens without a deliberate action. For a learner who cannot press a button it is a real gap, and the choice is the project owner's.
- "Your last answer was saved" is shown but not spoken after the learner has left the quiz.
- With a burst of noise every 1.5 seconds, a clear "yes" was accepted in only 1 of 6 simulated runs. The others sent nothing.
- "I know what geometry means, please open the long lesson" gets an answer about geometry when it is said on a lesson page. "Read the whole thing on health and hygiene" is met with a question.
- "Open the full lesson" does not know that "the Indus civilisation one in full" means the full lesson. It opens the summary.
- Many requests at the same moment on the very first start can fail to read the new signing key on Windows (6 of 400 simulated starts with 16 threads). Trying again works. The fault is older than this sprint.
- The sentences that the reviews supplied were used to tune the rules. They are regression tests now, not independent evidence.

Speed was not changed. The performance review found that speech recognition works out the language of every request, which takes about half of its time. Fixing the language makes long pauses easier to cut off, so the waiting times have to change with it. That work follows the microphone test.
