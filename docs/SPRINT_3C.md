# Sprint 3C: quiz delivery reliability

25 December 2026. Local branch `feature/voice2learn-hands-free`, not pushed. No package and no database change.

**Evidence level.** Real server, real Chrome and a temporary SQLite database, with synthetic learners. Lost replies were made by the test: the server handled the request, and the browser was then told the connection had failed. Speech input and output were mocked.

## The two suspected bugs were real

| Suspected bug | Before | After |
|---|---|---|
| The answer is saved, but the reply is lost | The learner saw "We couldn't check whether your answer was saved" and never got the result, whether it was right or wrong | The app looks that answer up and shows its real result. It is sent once and counted once |
| Two tabs open the same question. The first answers right, the second wrong | The second tab said "You got it right!" with no points | "You already answered this question", with the first answer and whether it was right |
| The same, with wrong first and right second | The second tab said "Good try", as if the right answer were wrong | The same message as above |

The points were never wrong. The database already allowed one attempt per learner and question. Only what the learner was told was wrong.

## How it works now

1. The browser makes a random id for each answer it sends. The server saves the attempt under that id. The `attempts` table already had an `id` column, which the server used to fill in itself, so the table is unchanged.
2. If the reply is lost, or takes more than 10 seconds, the browser asks for that id: `GET /api/quiz/attempts/{id}`. This only reads.

| The server says | The learner gets |
|---|---|
| Saved | The normal result, with its points |
| Not saved | The same question with the same choice, and "Your answer was not saved". It is sent only if the learner submits again |
| No reply | "We couldn't check whether your answer was saved". "Try again" repeats the check, not the answer |

- **Exact match only.** A result is shown only for the same id and the same learner. Another learner's id gives the same reply as one that does not exist.
- **Late arrival.** If "not saved" is followed by the first request arriving after all, sending the same choice again uses the same id, so it returns the first result and counts once. A different choice gets a new id, and is reported as already answered.
- **Same moment.** The server now takes the write lock before it looks for an earlier attempt. Before, two tabs answering at the same instant could give one of them an error.
- **This session's count.** An answer that was not counted no longer raises "answered" in the quiz header.

Files: `database.py`, `routes/quiz.py`, `schemas.py`, `api.ts`, `types/index.ts`, `QuizView.tsx`, `QuizFeedback.tsx`.

## Results

| Check | Result |
|---|---|
| New browser tests on the old code | Lost reply (right and wrong) and two tabs (both orders) failed, showing the messages in the first table |
| Backend tests, 10 new | 350 passed |
| Browser tests, 11 new | 310 passed, 4 skipped (they need generated speech files and local Whisper) |
| Lint, type check, production build | passed |

The new browser tests cover right and wrong answers, both tab orders, a check that fails twice and then works, an answer that never arrived, an answer that arrives late, a reply that never comes, leaving the page or signing out during the check, and keyboard use at 320 pixels.

Five safeguards were broken on purpose in a separate copy, and tests failed for each: sending the answer again, counting a duplicate, no write lock, looking up another learner's answer, and treating every repeat as the same attempt. The first two were broken together.

```powershell
npx playwright test quiz-delivery --trace off
```

Run it from `frontend`. The backend tests are in `tests/test_quiz_delivery.py`, and `HANDOFF.md` has the command.

| Not saved, 320 | Already answered, 320 |
|---|---|
| ![The choice is kept and the message says it was not saved](review-assets/sprint-3c/not-saved-320.png) | ![The first answer is named and nothing was counted](review-assets/sprint-3c/already-answered-320.png) |

## Limits

- The id is kept in memory. If the learner reloads, closes or leaves the page before the check finishes, the answer still counts but its result is not shown again.
- "Not saved" means not saved at that moment. A request that is still travelling can arrive later. That is safe, as described above.
- The rating and difficulty on a recovered result are the learner's current values, not those at the moment of the answer.
- Each question can still be answered once per learner, as before. There is no way to practise it again.
- Real network loss, a real phone and a screen reader were not tested. The Unslop pass was not run. The screens were reviewed by eye.

## Local Git

This report is committed together with the fix, on top of the Sprint 3B checkpoint (`e11f4c9` for the application and `9040431` for the documents). Nothing was pushed or merged.
