# Sprint 3A: offline routes and hands-free navigation

25 December 2026. Branch `fix/prevent-silent-transcription`, uncommitted and unstaged. No package was added.

**Evidence level.** Every check used a temporary database, synthetic learners and scripted transcripts, with no Groq key or model configured. The browser tests drive the real app, but the words are supplied by the test. Nothing here shows how well speech is recognised, or how a real learner copes.

## What was wrong and is now fixed

| # | Before | Now | Where |
|---|---|---|---|
| 1 | "Open social science" opened a **quiz**, and "open social science lesson" opened **Science** | Both open Social Science | `interpreter.py`, `navigation.ts` |
| 2 | "Don't open quiz", "I don't want a quiz" and "exit quiz" all opened a quiz. "Don't go home" went home | A refusal goes nowhere and says so. "Exit quiz" goes home | `voice/navigation.py` |
| 3 | "Open maths or english" picked English | The app asks which one | `voice/navigation.py`, `runtime.py` |
| 4 | "Conform" was close enough to "confirm" to submit an answer that was waiting. A language model could also return "confirm" | Submitting, confirming and signing out need the exact words, and a model can never return confirm or sign out | `interpreter.py`, `understanding.py` |
| 5 | "Geography unit 1" opened a History chapter. "Maths chapter ten" and "the second chapter of maths" opened chapter 1 | Each opens the right chapter, or says it does not exist | `resolver.py` |
| 6 | 12 of the 24 chapters have no lesson. The app said "I have opened Science Unit 5" and showed the dashboard | It says there is no lesson yet and shows that subject's chapters | `runtime.py` |
| 7 | The chapter lookup returned `/dashboard?subject=…`, which no page read | The chapter list opens on that subject | `SubjectExplorer.tsx` |
| 8 | `POST /curriculum/resolve` rejected its own id `social_science` | Accepted | `resolver.py` |
| 9 | "Next idea" was handled twice, so "go back" had to be said twice | One step each | `ConceptCard.tsx`, `ConceptViewer.tsx` |
| 10 | The lesson page advertised "repeat point", which no command reached | It repeats the last key point read | `AudioNarrationBar.tsx` |
| 11 | A command the page could not do was reported as "completed" | The app says it does not work on this screen | `VoiceStatusBar.tsx` |
| 12 | A slow lesson could replace the one opened after it, and overwrite the saved position | The late reply is ignored | `ConceptViewer.tsx` |
| 13 | A session ending during "open lesson" also changed the page to return to | The page is kept | `VoiceStatusBar.tsx` |
| 14 | A late 401 from an old session signed out the new one | Only the current session can end | `api.ts` |
| 15 | "Go back" on the first page could leave the app | It opens the dashboard | `navigation.ts` |
| 16 | "Go back" after "say yes to submit" left the quiz | It means "no": the question stays and nothing is submitted | `QuizView.tsx` |
| 17 | Commands typed on the Voice page were recognised and then ignored | They run like spoken ones | `VoiceView.tsx` |

Findings 1 to 5 were reproduced before the change by running the phrases through the real code. For 12, 13, 14 and 16, and for the sign-out question, removing the safeguard made the matching browser test fail. The others were found by reading, and have a test unless listed under gaps.

## Voice commands

| Goal | Say | Result |
|---|---|---|
| Home | "home", "go home", "exit quiz" | Dashboard |
| Subjects | "show subjects", "change subject" | Dashboard, and the four names are spoken |
| Open a subject | "open maths", "study English" | The saved place in that subject, or its first lesson |
| Chapters | "show maths chapters", or "show chapters" inside a subject | The chapter list, and the ones with lessons are spoken |
| One chapter | "science chapter 2", "geography unit 1", "go to force and motion" | Its first lesson |
| One chapter, short | "chapter 2" | Uses the subject on screen. With none, the app asks |
| Next or previous chapter | "next chapter", "previous unit" | The nearest chapter with a lesson |
| Next or previous lesson | "next lesson", "next idea", "next" | One idea within the chapter |
| Listen | "read lesson", "repeat point" | Reads aloud |
| Quiz | "start quiz", "maths quiz" | Quiz |
| Answer | "option B", or the words of the option | Selects only |
| Submit | "submit answer", then "yes" | Submits after the question |
| Next question | "next question" | After the feedback, or after a loading error |
| Back | "back", "go back" | Previous page in the app |
| Repeat | "repeat", "say that again" | The lesson, the question, or the last message |
| Progress | "show my progress" | Progress page |
| Voice page | "open voice assistant" | Voice page |
| Sign out | "log out", then "yes" | Asks first, because signing in again needs the PIN typed |

"Yes" after "log out" is answered before the quiz sees it, so it cannot submit an answer. Any other request, a page change or stopping the microphone drops the sign-out question. In a quiz, "choose science" is treated as an answer.

## Routes

`tests/test_navigation.py` compares every path and method in `frontend/src/api.ts` with the registered FastAPI routes. All match. A one-off comparison of the response fields found two mismatches in the frontend types, both fixed: `concept_id` was missing, and `concept_count` was promised for a single chapter, which the server does not send there.

| Route | Sign-in | Used by |
|---|---|---|
| `GET /api/health` | no | Not called by the app |
| `POST /api/auth/register`, `/login` | no | Sign-in form |
| `GET /api/auth/me` | yes | Client function exists, never called |
| `GET /api/subjects` | no | Dashboard |
| `GET /api/lessons/{id}` | no | `/lesson/:id`, the older lesson page |
| `GET /api/curriculum/subjects`, `/subjects/{id}/terms/{term}`, `/chapters/{id}` | no | Chapter list, "next chapter" |
| `GET /api/curriculum/concepts/{id}/lesson` | no | Lesson page |
| `GET /api/curriculum/subjects/{id}`, `/concepts/{id}` | no | Client functions exist, never called |
| `POST /api/curriculum/ask` | yes | Client function exists, never called. Spoken questions use `/voice/interpret` |
| `POST /api/curriculum/resolve` | no | Client function exists, never called. The agent uses the same lookup directly |
| `GET /api/progress/{id}`, `/{id}/position`, `POST /api/progress/position` | own record only | Dashboard, progress, "open lesson", lesson page |
| `GET /api/quiz/next`, `POST /api/quiz/answer` | own record only | Quiz |
| `POST /api/voice/transcribe`, `/interpret` | yes | Voice bar, and typed text |
| `POST /api/agent/run` | yes, uses the signed-in learner | Requests that are not a fixed command |

Sign-out has no route. The app deletes its token, and a copied token would stay valid until it expires.

`POST /api/agent/run` now reads the subject from `context.current_url`, for example `/quiz?subject=english`. It answers unclear requests, chapter lists and "chapter 2" itself, before any language model.

## Results

| Check | Result |
|---|---|
| Backend tests, including 46 new | 330 passed |
| Browser tests, including 17 new | 257 passed in the full run, plus 2 added and passed afterwards. 4 skipped (they need generated speech files and local Whisper) |
| Lint, type check, production build | passed |

Backend, from `backend`:

```powershell
$env:STT_PROVIDER='local'; $env:GROQ_API_KEY=' '; $env:VOICE2LEARN_GROQ_API_KEY=' '; $env:VOICE2LEARN_DATABASE_PATH="$env:TEMP\v2l-test.sqlite3"; .\.venv\Scripts\python.exe -m pytest tests -q
```

Browser, from `frontend` (about two minutes; add `navigation` for the new tests only):

```powershell
npx playwright test --trace off
```

## Remaining gaps

- **Not hands-free:** starting the microphone and signing in. "Try again" works by voice since Sprint 3B. The PIN is typed on purpose.
- Speech cannot interrupt the app while it is talking.
- Commands are matched as whole phrases in English. Other wordings go to the lookup, which asks when it finds nothing.
- With a Groq key set, other wordings go to that model. That path was not run in this sprint.
- "Yes" to signing out or submitting can come from someone else in the room.
- If the connection drops after an answer is sent, the app cannot tell whether it was saved.
- On a phone the voice bar hides its text, so the sign-out question is only spoken there. This was fixed in Sprint 3B.
- Twelve chapters still need lessons. That is content work.
- No design review tool was run. The visible changes are one line in the lesson's command list and the "Sign out?" status text on wider screens. One phone-sized screenshot was checked.
