# Handoff

Updated 25 December 2026, part-way through Sprint 3D. The work is on the local branch `feat/voice-interaction-and-quiz-engine`, started from the Sprint 3C commit `faf76da`. It is not pushed. Application work continues one scoped sprint at a time. Research, recordings and testing with people are paused, and the application work does not wait for them.

| Read this | For |
|---|---|
| `docs/SPRINT_3C.md` | Lost quiz results and two tabs, latest test results and limits |
| `docs/SPRINT_3B.md` | Voice messages on phones, "try again" and gaps |
| `docs/SPRINT_3A.md` | Voice navigation and route checks |
| `docs/SPRINT_2_5_REVIEW.md` | What Sprint 2.5 fixed, measurements, limits, questions for Codex |
| `docs/PRIVACY_AUDIT.md`, `docs/OFFLINE_READINESS.md` | What is stored or sent, and what needs internet |
| `docs/SPEECH_EVALUATION.md` | How speech timing works, and Sprint 2 measurements |
| `docs/VOICE2LEARN_REVIEW.md` | Sprint 1 findings |

## Sprint 3D: done and not done

| Part | State |
|---|---|
| Quiz option order (`app/quiz/option_order.py`, `grading.py`) | Done, commit `4a7136a`. Always answering B was right for 35 of 77 questions (45.5%). Over 77,000 synthetic presentations each fixed letter is now right 22.7% to 26.4% of the time (`python -m app.tools.option_order_report`) |
| Command rules (`app/voice/intents.py`, `interpreter.py`) | Done. See the scores below |
| Voice scrolling | Not built. The wording is understood, and the app says it cannot do it yet |
| Pause, resume, speed, sentence and paragraph controls | Not built. Same reply |
| Barge-in, screen-width and accessibility checks, broken-copy tests of the command rules, `docs/SPRINT_3D.md` | Not started |

**Command scores, wording only, no speech recognition.** An independent tester wrote 200 cases without seeing the code (`backend/tests/spoken_command_cases.json`). The Sprint 3C rules got 93 (46.5%) with 2 harmful actions. The first version of the new rules got 122 (61%) with 1 harmful action. After tuning, a second unseen set of 150 cases (`spoken_command_cases_2.json`) gave 114 (76%) with 1 harmful action, where the Sprint 3C rules got 63 (42%). That 76% is the fair estimate for new wording. Short requests did well (45 of 50) and long, indirect ones did not (10 of 30). After tuning on both sets the rules get 189 of 200 and 142 of 150 with no harmful action, which only shows that they have not gone backwards.

To continue:

1. **Scrolling.** Add `frontend/src/voice/scroll.ts`: use the open dialog or else `main`, find the scrollable element, move by a share of the visible height, respect reduced motion, and never click or move focus. Then remove those ids from `NOT_BUILT_YET` in `intents.py`.
2. **Narration.** Add one module that owns the reading state, split into sentences. Pause remembers the sentence and resume reads it again. Today the microphone never opens between the parts of a lesson, so a learner cannot say "pause" during a reading. A short listening gap after each paragraph is the safe fix. Barge-in stays off by default.
3. `ConceptViewer.tsx` never updates `narrationState`, so the highlight on `ConceptCard` does not work. The narration module should drive it.
4. `VoiceProvider.tsx`, `VoiceStateMachine.ts`, `useVoiceController.ts` and `AudioCapture.ts` in `frontend/src/voice` are not used by the app.

## State at the end of Sprint 3C

| Check | Result |
|---|---|
| Backend tests, temporary database | 350 passed (Sprint 3C) |
| Browser tests, scripted transcripts | 310 passed (Sprint 3C) |
| Browser tests, local Whisper and synthetic voices | 4 passed |
| Lint, type check, production build | passed |
| Sprint 2.5 benchmark, 88 spoken steps | Sprint 2: 74 correct, 4 wrong actions. Sprint 2.5: 82 correct, 0 wrong actions |

Not tested: a physical microphone or speakers, children, Indian English, people who stutter, or a classroom.

## Next step

1. The owner runs the settings command in `docs/PRIVACY_AUDIT.md` to see whether a Groq key is set.
2. Codex reviews the five points in section 10 of the Sprint 2.5 review.
3. Wait for the research findings before the curriculum expansion or a UI redesign. Do not edit `docs/research/`, which belongs to that thread.

## What changed in Sprint 2.5

- **Answers** (`quizAnswer.ts`, `QuizView.tsx`): sentence parts instead of whole sentences, and a reason when nothing was chosen.
- **Timing** (`endpoint.ts`, `useVoice.ts`, `VoiceStatusBar.tsx`): no decision while a new sound is starting, and a late transcript cannot act on a new question, page or learner.
- **Pauses** (`endpoint.ts`, `MicSensitivityModal.tsx`): only understood sentences count, the wait can shrink, and "Forget My Pauses" clears it. Sprint 2 pause values are ignored. "Give me more time" is kept.
- **Signing key** (`security.py`): complete before it is visible. Existing keys are unchanged, so nobody has to sign in again because of this sprint.
- **Logs** (`voice.py`, `agent.py`, `assistant.py`, `understanding.py`, `groq.py`, `runtime.py`, `provider.py`, `config.py`, `main.py`): no learner data. `VOICE2LEARN_LOG_LEVEL=INFO` adds outcomes and timings.
- **Offline** (`styles.css`, `speech.ts`, `provider.py`): no web font, voices on the computer first, and no model check on the internet.

**After updating from before Sprint 2, every learner signs in once more with their existing PIN.** Old tokens were signed with a key published in the source code, so they are no longer accepted. Progress is unchanged.

## What changed in Sprint 2

### Sign-in and authorization

- `backend/app/api/dependencies.py`: `require_own_record` returns 403 unless `learner_id` is the signed-in learner. Used by the quiz, progress and position routes.
- `backend/app/api/routes/agent.py`: uses the signed-in learner and ignores the id in the request. `voice.py` and `curriculum/ask` need a token.
- `backend/app/core/security.py`: signing key from `VOICE2LEARN_SECRET_KEY`, or a random one saved beside the database as `.voice2learn-secret-key` (ignored by git). Tokens carry a PIN version, so changing a PIN ends old sessions.
- `backend/app/core/throttle.py` (new): after 5 wrong PINs for a nickname, waits grow from 30 s to 15 min. In memory, so a restart clears them.
- `backend/app/tools/set_learner_pin.py` (new): an adult resets a PIN or adds one to an old profile, keeping progress.
- `backend/app/api/routes/learners.py` removed: it created profiles without a PIN and the app no longer used it.
- `frontend/src/api.ts`, `App.tsx`, `AuthModal.tsx`, `Welcome.tsx`, `Navbar.tsx`: token on every call, return to the same page after a session ends, password-manager support, Show PIN, sign out on phones.

### Answers and submission

- `frontend/src/voice/quizAnswer.ts`: accepts only listed sentence shapes. "Anything except Mars" is not one, so the app asks again.
- `frontend/src/pages/QuizView.tsx`, `QuestionCard.tsx`, `VoiceStatusBar.tsx`: a spoken "submit" asks "You chose option B: … Say yes". Only a clear yes submits. Touch and keyboard still submit with the button, because choosing and pressing are already two steps.
- `backend/app/voice/interpreter.py`: near matches never submit, and "no submit" or "no option B" is not a command.

### Knowing when the learner has finished

- `frontend/src/voice/endpoint.ts` (new): timing rules and pause profile, with no microphone code, so they are unit-tested.
- `frontend/src/useVoice.ts`: transcribes while still recording.
- `MicSensitivityModal.tsx`: "Give me more time to finish speaking".

### Documents

- `docs/RESEARCH_AND_NOVELTY.md`: two false citations replaced, and overclaims corrected.
- `docs/API_REFERENCE.md` section 2.3: which endpoints need a token.

### Exact files changed in Sprint 2

Compared with a copy taken before the sprint. The working tree also contains Sprint 1 and earlier uncommitted edits, so `git status` lists more.

**Added**

- `backend/app/core/throttle.py`, `backend/app/tools/set_learner_pin.py`
- `backend/tests/conftest.py`, `backend/tests/test_authorization.py`
- `frontend/src/voice/endpoint.ts`
- `frontend/e2e/confirm-submit.spec.ts`, `endpoint.spec.ts`, `pause-capture.spec.ts`, `sign-in.spec.ts`
- `frontend/e2e/benchmark/manifest.json`, `endpointing.bench.ts`, `vad_compare.py`
- `frontend/playwright.bench.config.ts`
- `docs/SPEECH_EVALUATION.md`, `docs/benchmarks/endpointing-2026-12-23.jsonl`

**Removed**

- `backend/app/api/routes/learners.py`

**Modified**

- `.gitignore`, `HANDOFF.md`
- `backend/app/main.py`, `backend/app/api/dependencies.py`, `backend/app/api/schemas.py`
- `backend/app/api/routes/`: `agent.py`, `auth.py`, `curriculum.py`, `progress.py`, `quiz.py`, `voice.py`
- `backend/app/core/config.py`, `backend/app/core/security.py`, `backend/app/db/database.py`, `backend/app/voice/interpreter.py`
- `backend/tests/`: `test_agent_runtime.py`, `test_agent_voice_integration.py`, `test_curriculum_rag.py`, `test_curriculum_resolver.py`, `test_groq_stt.py`, `test_learning.py`, `test_quiz.py`, `test_voice.py`
- `frontend/src/`: `App.tsx`, `api.ts`, `styles.css`, `useVoice.ts`, `types/index.ts`, `voice/quizAnswer.ts`
- `frontend/src/components/`: `auth/AuthModal.tsx`, `layout/Navbar.tsx`, `quiz/QuestionCard.tsx`, `voice/MicSensitivityModal.tsx`, `voice/VoiceStatusBar.tsx`
- `frontend/src/pages/QuizView.tsx`, `frontend/src/pages/Welcome.tsx`
- `frontend/e2e/`: `hands-free-quiz.spec.ts`, `make-speech.mjs`, `quiz-answer.spec.ts`, `real-speech.spec.ts`, `voiceHarness.ts`
- `docs/`: `API_REFERENCE.md`, `END_TO_END_WORKFLOWS.md`, `PROJECT_TECHNICAL_SPECIFICATION.md`, `RESEARCH_AND_NOVELTY.md`, `VOICE2LEARN_REVIEW.md`

No package was added. `docs/research/` belongs to a separate literature review.

Left uncommitted on purpose: `.vscode/`, `backend/delete_user.py`, `experiments/`, `docs/research/`, `docs/EVALUATION_REPORT.md`, `docs/CONFIRMATION_PILOT.md`, `docs/EXPERIMENT_READINESS.md` and the edits to `docs/RESEARCH_AND_NOVELTY.md`. Do not run `delete_user.py`.

## Run the checks

PowerShell. The blank values force local operation, and tests use temporary databases.

Backend, from `backend`:

```powershell
$env:STT_PROVIDER='local'; $env:GROQ_API_KEY=' '; $env:VOICE2LEARN_GROQ_API_KEY=' '; $env:VOICE2LEARN_DATABASE_PATH="$env:TEMP\v2l-test.sqlite3"; .\.venv\Scripts\python.exe -m pytest tests -q
```

Do not set `VOICE2LEARN_STT_PROVIDER` for pytest: it makes 13 Groq tests fail. Close that terminal afterwards so the variables do not linger.

Frontend, from `frontend` (needs Chrome; starts its own servers on 8010 and 5183):

```powershell
npm run lint; npm run build; npm run test:e2e
```

Real local Whisper (needs the cached `small` model and the Windows David and Zira voices):

```powershell
node e2e/make-speech.mjs "$env:TEMP\v2l-speech"; $env:V2L_SPEECH_DIR="$env:TEMP\v2l-speech"; npx playwright test real-speech --workers 1 --trace off
```

Reset a forgotten PIN, from `backend`:

```powershell
.\.venv\Scripts\python.exe -m app.tools.set_learner_pin <nickname>
```

## Remaining limitations

- Speech near the learner while the microphone waits joins the utterance and usually causes a repeat.
- A bystander can say "submit answer" and then "yes". Confirmation lowers this risk and does not remove it.
- Beside a strong fan the loudness detector may never hear silence. The app then answers after about 6.5 s of sound plus transcription.
- Speech cannot interrupt narration, and the microphone needs a click after a stop or reload.
- A nickname can be locked for up to 15 minutes by someone entering wrong PINs on purpose. Registration shows whether a nickname is taken.
- A 4-digit PIN protects against casual misuse only. Use HTTPS if the app is ever served beyond one computer.
- Open from Sprint 1: contrast, explanations for the 77 questions.

## Known content issues (documented, not changed)

Counted from the 77 seeded questions in a temporary database.

- **Answer positions are biased.** The correct answer is A 7 times, B 35, C 34 and D once. Always choosing B scores 45%, and never choosing D costs almost nothing. By subject, A/B/C/D: English 0/7/4/0, Mathematics 1/12/5/0, Science 6/7/11/0, Social Science 0/9/14/1.
- **Answer length may also give answers away.** The correct choice is the single longest in 29 of 77 questions.
- **No explanations or hints.** The `explanation` and `hint` columns are empty for all 77 questions, so a wrong answer teaches nothing.
- **Effect:** ability ratings and progress can rise through guessing, so they should not be used as evidence of learning.
- **Fix with care:** seeds use `INSERT OR IGNORE`, so corrected questions do not reach existing databases. Choices need reordering with their keys, checked by a test, and explanations need an educator's review.

## For Codex to review

See section 10 of `docs/SPRINT_2_5_REVIEW.md`. Still open from Sprint 2: which routes are listed as public in `test_authorization.py`, and the citations in entries 2 to 4 of `docs/RESEARCH_AND_NOVELTY.md`.

## Most useful hardware check

Test with a real microphone and laptop speakers, using adult volunteers: normal speech at 0.5 m and 1.5 m, a fan on and off, and narration playing with the microphone open. That decides two things: whether Silero VAD is needed in the browser, and whether narration can be interrupted by voice. Record 20 commands per condition with every failure listed.
