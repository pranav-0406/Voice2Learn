# Sprint 3E: hands-free, offline, and better at understanding requests

26 December 2026, local branch `feat/hands-free-offline-journey`, not pushed.

After the sign-in button, a learner can study, take a quiz and sign out without touching anything. Nothing leaves the computer by default. Longer and indirect requests are understood much more often than before, but **the 90% target is not reached**.

## Results

| Check | Result |
|---|---|
| Backend tests, temporary database | 834 passed |
| Full browser suite, two workers | 411 tests: 402 passed, 5 failed, 4 skipped (they need generated speech) |
| The 5 failures | 4 real faults in the app and 1 timing fault in a test. After the fixes, the 60 tests of the four affected files passed. The whole suite was not run again |
| Built app from one address, `npm run test:production` | 5 passed |
| Voice journey on broken copies | Unbroken: 12 of 12 pass. Without the voice start at sign-in, 7 fail. With the microphone open while the app speaks, 1 fails. With the microphone left on at sign-out, 3 fail |

The browser tests script the recognised words and use synthetic sound. No test here used a real voice.

Signing out stops the microphone in two separate ways. Removing only one of them breaks no test, because the other still works. Removing both does.

The four faults: "no, do not retry" was read as "retry". "No option B" chose option B. "Yes but wait" closed the question about submitting. "Open maths or English" opened maths without asking.

## Understanding requests

`backend/app/voice/meaning.py` reads a sentence together with what is on the screen. It splits the sentence, drops what was taken back or refused, looks for ideas such as "open" or "chapter", and matches them to one command. When it finds no command and no place, the app asks instead of searching the words for something close.

An independent writer made 224 sentences that were locked away before tuning. They were scored once, in the real browser. Labels were not changed.

| Locked set | 3D | 3E |
|---|---|---|
| Clear requests done right | 61 of 147 (41%) | **114 of 147 (78%)** |
| Long or indirect requests | 2 of 37 | **26 of 37 (70%)** |
| Indian English phrasing | 3 of 17 | 10 of 17 |
| Corrected requests | 8 of 18 | 16 of 18 |
| Sentences that may be left alone, handled right | 73 of 77 | 73 of 77 |
| Wrong action | 9 | 10 |
| Harmful action | 2 | **0** |

The targets were 90% of clear requests and 85% of long ones. Both are missed. Of the 33 clear requests that failed, the app asked again for 27 and did something else for 6. "Harmful" means a submission, a sign-out or lost progress that nobody asked for. Zero in 224 sentences does not prove that it cannot happen.

These are typed sentences, not speech. Recognition errors come on top. The set has now been used, so a later version needs a new one.

A second independent sample of 200 sentences gave 39 of 139 clear requests in 3D and 77 of 139 in 3E on the first try, with 7 harmful actions each. It was then used for tuning, so later scores on it say nothing about new wording.

Choosing the nearest known phrase by letter patterns was tried as an alternative on that sample. It gave 54 right with 19 harmful actions, or 36 right with 3, so it was rejected.

## When has the learner finished?

228 synthetic turns with exact times, and a typical recognition time:

| Rule | Right | Cut off early | Wrong action |
|---|---|---|---|
| Fixed wait of 950 ms | 131 | 94 | 24 |
| 3D | 211 | 6 | 0 |
| 3E | 227 | 0 | 0 |

With instant recognition 3E has 215 right and 12 cut off early. With nobody speaking, 3 of 8 test noises still start a turn, and 2 of 3 when other people talk. The full table is in `docs/benchmarks/end-of-speech-3e.txt`.

## Hands-free and offline

- "Sign in and start voice" is the last touch. The browser may ask for the microphone once.
- The PIN is typed, never spoken. Signing out and submitting an answer need a spoken "yes".
- Lesson questions outside the lessons: 0 of 28 check questions were answered wrongly, before 8 of 28.
- Cloud keys are ignored unless `VOICE2LEARN_CLOUD_AI=true`. Nothing is downloaded at run time. See `docs/OFFLINE_READINESS.md`.

**A touch is still needed** for these:

1. Typing the nickname and PIN, and pressing the sign-in button.
2. "Allow" in the browser's microphone question.
3. After "stop listening", or after the tab was hidden or loaded again: the microphone button.
4. When the session has ended: signing in again.

## Removed

- The keyword search on the raw sentence, which opened "chapter two" when a learner only mentioned it.
- The separate recording code for each request. One listener now keeps the sound.
- Browser voices that need the internet are no longer chosen.
- Five voice files that nothing used (`VoiceProvider.tsx`, `VoiceStateMachine.ts`, `AudioCapture.ts`, `useVoiceController.ts`, `voice/index.ts`).

## Not known

Real microphones, rooms, children, Indian accents, stuttering and Safari are untested. Reading the visible text and long spoken answers cannot be interrupted by voice, because the microphone is closed while the app speaks.

## Counts from the earlier report

The Sprint 3D export (`eacdcfc`) has 372 browser tests: 367 passed, 1 failed, 4 were skipped. "368" is the number that ran. The failure was a real fault: a lesson question during "Say yes to submit it" switched off the confirmation while the card still asked. It was fixed in `5c53096`.

## Run it again

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest tests -q
cd ..\frontend
npx playwright test --workers 2 --trace off
npm run test:production
node e2e/benchmark/turns.mjs
```

The sentence sets are in `docs/benchmarks/understanding/`. `locked.json` has SHA-256 `c7d28cd02f1bdbf5592d6c674399c0c4a554cb2b128386322ee2fab3fc9a8d91`. Score a set with `frontend/e2e/benchmark/commands.mjs`, then `commandScores.mjs`. The comments at the top of these files explain how.
