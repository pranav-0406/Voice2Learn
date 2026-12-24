# Sprint 2.5: engineering stabilisation

23 December 2026. Uncommitted, on branch `fix/prevent-silent-transcription`. No new package, model or service.

All speech in this document is synthetic. **Nothing here shows how the app works for children or for people who stutter.**

**In short:** all five of Codex's findings were real and are fixed, along with five more found on the way. In 88 spoken steps per version, wrong actions fell from 4 to 0 and needless repeats from 10 to 6, at the same speed. The app runs without internet after setup. Unusual sentences are still refused, and no real learner has tried it.

## 1. What was wrong, and how it was confirmed

Codex reported these after Sprint 2. Each was reproduced before it was changed, and its new test fails on the Sprint 2 code.

| Problem | Reproduced by | Root cause |
|---|---|---|
| "Sorry no option B" selected B. "I would choose option B" selected nothing | Unit test on Codex's sentences | Fixed list of whole sentences, and "no" always meant "replace my answer" |
| An early transcript was accepted just after the learner started speaking again | Codex's sequence in 20 ms steps | A new sound needs 100 ms to count as speech. A preview that finished in those 100 ms was accepted |
| The wait grew from 950 ms to 3 s after unfinished commands, and never shrank | Replay of six unfinished commands | Running out of time was saved as a 2 s "pause". Fluent speech saved nothing, so old values never left |
| Server and browser printed every transcript | Synthetic session with marker words | `print` and `console.log` left from development |
| Two servers starting together could read a half-written signing key | Six real processes started at the same moment | The key file was created first and filled afterwards |

Found during this sprint:

| Problem | Effect |
|---|---|
| A transcript acted on whichever question was on screen when it arrived | An answer to one question could select an option on the next |
| A slow assistant reply could move a learner who had already changed page or signed out | Unexpected navigation |
| Two quick clicks on Submit were stopped only by screen state | The database already refused a second attempt, but the request was sent twice |
| After Stop then Start, an old reply could reset the new session | Listening could stall |
| A voice from an internet service was preferred for reading aloud | Learner's words sent to that service |

## 2. What changed

### Answers: `frontend/src/voice/quizAnswer.ts`, `QuizView.tsx`

The matcher no longer compares whole sentences. It takes a sentence apart: optional opening words, a stated choice, optional closing words. A choice counts only when every other word is one it knows. That is why "I would probably choose B" now works and "anything except B" still does not.

- **Corrections:** "option A, sorry, I mean B" uses the last part. A bare "no" replaces an answer only if an answer came before it. "Wait no option B" has none, so nothing is selected.
- **Questions, refusals and two answers at once** select nothing, and the app now says which of these it heard.
- **Spoken numbers and symbols** are compared as digits: "two to three" matches "2:3".
- **It is a set of rules, not a language model.** It gives the same result each time and can be tested against every question. The price is that unusual wording is refused.

### Timing: `frontend/src/voice/endpoint.ts`, `useVoice.ts`

- While a new sound is less than 100 ms old, no decision is made. If it becomes speech, the preview is dropped. If it was a click, the decision continues. The delay is at most twice the length of the click.
- Each utterance remembers the learner, page, question, selected option and confirmation step from when it began. If any of these has changed when the words arrive, nothing happens and the app says: "The screen changed while you were speaking, so I did nothing. Please say it again."
- Stop, sign-out and leaving the page cancel the requests in progress.

**Trade-off:** a learner who taps an option while still speaking must repeat the spoken part. Repeating is cheaper than a wrong answer.

### Pauses: `endpoint.ts`, `MicSensitivityModal.tsx`

Each understood sentence saves its longest pause, or 0. The second longest of the last 10, plus 25%, is the wait. The zeros are what let the wait shrink again. Reasons and limits: `SPEECH_EVALUATION.md`, section 3.

The Sprint 2 values are not carried over, because they mix real pauses with time limits. "Give me more time" is kept. **Reset Default** now resets only the microphone level, and a new **Forget My Pauses** button clears the learned numbers.

### Signing key: `backend/app/core/security.py`

Each server writes a complete key to its own temporary file, then gives that file the real name in a step that cannot replace an existing file. One server wins and the others read its key. An existing valid key is never changed. A damaged one stops sign-in with instructions to restore or move it. The message no longer suggests deleting it.

### Privacy and offline use

See `PRIVACY_AUDIT.md` and `OFFLINE_READINESS.md`.

## 3. Answer phrases

A false selection changes the learner's answer. A false rejection costs a repeat. They are counted separately.

| Phrases, each tried with all 302 choices of the 77 questions | | False selections | False rejections |
|---|---|---|---|
| Development phrases, used while writing the rules | Sprint 2.5 | 0 of 12,374 | 0 of 6,942 |
| **Holdout phrases, first run** | Sprint 2 | 602 of 6,644 | 4,532 of 6,644 |
| | Sprint 2.5 | 2 of 6,644 | 908 of 6,644 |

The holdout was written and hashed before the new matcher was opened, and run once. The rules were not adjusted afterwards. The same author wrote both, so it is weaker evidence than phrases from real learners.

What it still gets wrong:

- **Refused:** "I reckon it's …", "Put me down for option B", "I said B but I want C".
- **Selected wrongly:** "Actually no" before the two choices that themselves begin with "No".

## 4. Whole sessions, with the real local speech model

16 sessions, two synthetic voices, run once on both versions. Details, raw results and one scoring mistake: `benchmarks/sprint-2-5/`. The Sprint 2 benchmark is unchanged, and its results (16/30, 24/30, 28/30) still stand for the version they measured.

| 88 evaluation steps per version | Sprint 2 | Sprint 2.5 |
|---|---|---|
| Correct | 74 | 82 |
| Wrong action | 4 | **0** |
| Nothing done, learner must repeat | 10 | 6 |
| Time from end of speech, median | 3.9 s | 3.9 s |
| Time from end of speech, 95th percentile | 5.0 s | 4.7 s |

**What improved**

| Session | Sprint 2 | Sprint 2.5 |
|---|---|---|
| Answers inside sentences ("I would choose option B") | 0/4 | 4/4 |
| Refusals ("sorry no option B") | 6/8, two wrong selections | 8/8 |
| New question opened while speech was being checked | 2/4, two wrong selections | 4/4 |
| Wait after six unfinished commands | 3,000 ms | 950 ms |

**What did not improve, in either version**

- **A 5 s pause after "option"** (2 of 2): the app stops waiting at 4 s and asks which option.
- **Someone else speaking 2 s after the answer** (2 of 2): "option B. What time is the bus coming?" is refused. Nothing wrong is selected, but the learner repeats.
- The other two are the scoring mistake: "yes" did submit the right answer once.

**How much to read into it.** Many steps are simple commands that both versions were expected to pass. The differences come from cases written to test known faults, so 82 against 74 shows that those faults are fixed. It is not a general accuracy figure. The time differences are within the variation of so few steps.

## 5. Test results

| Check | Sprint 2 | Sprint 2.5 |
|---|---|---|
| Backend tests, temporary databases | 268 passed | 284 passed |
| Browser tests, scripted transcripts | 156 passed | 242 passed |
| Browser tests, real local Whisper and synthetic voices | 4 passed | 4 passed |
| Lint, type check, production build | passed | passed |

New test files: `test_signing_key.py`, `test_privacy_logs.py`, `test_offline.py`, `test_seeded_choices.py`, and in the browser `answer-audit`, `lifecycle`, `privacy` and `offline`.

Three earlier expectations changed because the intended behaviour changed, not to make a test pass:

- "not Mars, Venus" now selects Venus, as the sprint request lists "Not B, C." The versions without a second answer still select nothing.
- The message after an unmatched "no" sentence now says that nothing was chosen, instead of the general wording.
- The pause tests describe the new learning rule, because the old one was the fault.

Two new tests were wrong at first and were corrected: one looked for a message that is visible for 0.2 s, and one used a sentence that never reaches the assistant.

## 6. Performance

- **Response time:** no measurable change in the benchmark.
- **Clicks:** a click while the app decides adds at most twice its own length.
- **Learners who pause:** the wait can rise after two slow sentences instead of five pauses. With local Whisper this did not slow the measured answers, because transcription takes longer than the wait.
- **Main script:** 128.33 kB compressed, was 126.60 kB. One request to Google Fonts is gone.
- **Speech model start:** 1.8 s, was 2.0 s, one measurement each, so treat as equal.
- **Less reliable than before:** nothing was found. One deliberate cost is that touching the screen while speech is being checked discards that speech.

## 7. Known limitations

- Synthetic voices only: two adult American English voices.
- After a failed transcription the message is on screen for about 0.2 s and is not spoken. Listening continues, but a learner may not know why nothing happened.
- A sound of 100 ms or longer counts as speech, so a cough during the check causes a new check.
- A learner's first two slow sentences get the default wait. "Give me more time" avoids this.
- The rules for sentences are English only.
- Signing out does not cancel the token on the server. More in `PRIVACY_AUDIT.md`.
- `VoiceProvider`, `AudioCapture` and `VoiceStateMachine` in `frontend/src/voice` are loaded but not used by any screen. They still contain console messages about sessions and sizes, without any words. Removing them is a separate decision.

## 8. Questions for the research thread

Not investigated here, and no claim is made about them.

1. How long do Class 6 learners, with and without speech differences, really pause inside a short answer?
2. Is one number per sentence enough to describe a learner's pace, or does it depend on the question?
3. Should the app ask "Did you mean B?" when it is unsure, or ask for a repeat? Which costs a learner with limited mobility less?
4. How often does local Whisper mishear Indian English, children's voices and stuttered speech in one-word answers?
5. How should a wrong selection be weighed against a repeat when the answer is confirmed before submission?

## 9. Needs a person or a real microphone

- Any learner speaking to it, with consent and supervision.
- A loudspeaker near the microphone, a fan, a classroom.
- Whether the new spoken messages are clear to an eleven-year-old.
- Windows voices heard with the internet disconnected.

## 10. For Codex to review

1. `quizAnswer.ts`: find a sentence that names a choice without choosing it and still selects it.
2. `useVoice.ts`: is `scopeOf` complete? What else on the screen could change the meaning of an utterance?
3. `endpoint.ts`: try sequences other than one new sound, such as several clicks close together.
4. `security.py`, `_create_key`: behaviour on a network drive or a file system without hard links.
5. `docs/benchmarks/sprint-2-5/manifest.json`: are the expected results fair to both versions?

## 11. Repeat the work

Commands are in `HANDOFF.md`. The Sprint 2 benchmark (`frontend/e2e/benchmark/manifest.json`, `endpointing.bench.ts` and its results file) is unchanged.

## 12. Files

**Added**

- `backend/tests/test_offline.py`
- `backend/tests/test_privacy_logs.py`
- `backend/tests/test_seeded_choices.py`
- `backend/tests/test_signing_key.py`
- `docs/benchmarks/sprint-2-5/manifest.json`
- `docs/benchmarks/sprint-2-5/README.md`
- `docs/benchmarks/sprint-2-5/results-2026-12-23.jsonl`
- `docs/benchmarks/sprint-2-5/summarise.py`
- `docs/OFFLINE_READINESS.md`
- `docs/PRIVACY_AUDIT.md`
- `docs/SPRINT_2_5_REVIEW.md`
- `frontend/e2e/answer-audit.spec.ts`
- `frontend/e2e/answer-holdout.json`
- `frontend/e2e/benchmark/sessions.bench.ts`
- `frontend/e2e/lifecycle.spec.ts`
- `frontend/e2e/offline.spec.ts`
- `frontend/e2e/privacy.spec.ts`
- `frontend/e2e/seeded-choices.json`

**Changed**

- `.gitignore`
- `backend/.env.example`
- `backend/app/agent/runtime.py`
- `backend/app/api/routes/agent.py`
- `backend/app/api/routes/voice.py`
- `backend/app/core/config.py`
- `backend/app/core/security.py`
- `backend/app/main.py`
- `backend/app/qa/assistant.py`
- `backend/app/qa/groq.py`
- `backend/app/stt/provider.py`
- `backend/app/voice/understanding.py`
- `docs/SPEECH_EVALUATION.md`
- `frontend/e2e/confirm-submit.spec.ts`
- `frontend/e2e/endpoint.spec.ts`
- `frontend/e2e/make-speech.mjs`
- `frontend/e2e/pause-capture.spec.ts`
- `frontend/e2e/quiz-answer.spec.ts`
- `frontend/e2e/voiceHarness.ts`
- `frontend/src/api.ts`
- `frontend/src/components/voice/MicSensitivityModal.tsx`
- `frontend/src/components/voice/VoiceStatusBar.tsx`
- `frontend/src/pages/QuizView.tsx`
- `frontend/src/speech.ts`
- `frontend/src/styles.css`
- `frontend/src/types/index.ts`
- `frontend/src/useVoice.ts`
- `frontend/src/voice/endpoint.ts`
- `frontend/src/voice/quizAnswer.ts`
- `HANDOFF.md`

Nothing was removed.
