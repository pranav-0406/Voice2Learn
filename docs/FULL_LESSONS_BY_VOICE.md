# Full lessons by voice

26 December 2026, local branch `feat/hands-free-offline-journey`, not pushed.

The app has 24 long lessons, one for each chapter. Voice could open none of them. Now it can open all 24.

## What was wrong

Checked on a new temporary database, and on one with the curriculum summaries loaded:

| Link from a chapter to its full lesson | Chapters |
|---|---|
| Right | 7 |
| Leads to a lesson id that does not exist | 6 |
| Empty | 11 |

These are the figures the Science draft reported. The links were only half of the problem: the browser and the server both refused every `/lesson/` address, and no request could name one.

## What a learner can say

| Words | Result |
|---|---|
| "Open plants" | The summary, as before, and "Say full lesson for the longer one" |
| "Full lesson" on a summary page | The full lesson of that chapter |
| "Full lesson on plants", "full lesson science chapter 4" | That lesson |
| "Short lesson" on a full lesson | The summary |
| "Full lesson on the world of" | "Which full lesson?" with the names. A name, "the second one", a correction and "cancel" work. After three unclear answers the app gives up and says so |
| "Full lesson on prepositions" | There is only a summary, so the app says that and offers the summary or the full lesson of the chapter |
| "Science chapter 5" on a new database | The full lesson, because this chapter has no summary there. The app says so |

On a full lesson, reading aloud, pausing, questions, next chapter, "start quiz" and "continue my lesson" work. The quiz starts with the questions of that lesson. When they run out, the app says that the next question is about the whole subject.

## How it works

1. `backend/app/voice/meaning.py` turns the sentence into a request such as `full lesson science chapter 4 about plants`.
2. `backend/app/curriculum/lesson_choice.py` looks that up in the curriculum and returns one address, a question or an honest "no". An address is always built from an id in the database, and never from the learner's words.
3. `isAppRoute` in `frontend/src/voice/navigation.ts` checks the address again, so a wrong reply cannot open anything outside the app's pages.

**Links.** New databases get the right ones. In an existing database the stored link is left as it is and checked when read: a link to a missing lesson, or to another subject, is replaced by the known one. Six old lesson ids lead to the current ones, so old bookmarks work.

**Saved place.** A new table, `learner_lesson_position`, keeps the last full lesson. The summary table is unchanged. "Continue my lesson" opens the newer of the two. Opening a lesson changes no progress.

## Evidence

| Kind of check | Result |
|---|---|
| Text recognition and routes, no browser | 24 chapters, by name and by number, on two databases. Part of 981 passing backend tests |
| Browser flow, scripted words and synthetic sound | 7 tests, including one offline session from sign-in to signing out with no key, click or touch |
| Full browser suite | 419 tests: 414 passed, 1 failed, 4 skipped (they need generated speech). The failure was a test that expected no maths chapter after chapter 3. Voice now reaches chapters 4 to 6, so the expectation was updated and the test passes |
| Built app from one address | 5 checks passed |
| Broken copies | With the lesson address refused, 3 of the 7 tests fail. With the choice forgotten, 2. With the place not saved, 1. With the quiz not told the lesson, 1 |
| Real speech | **None** |

The sentences in these tests were written together with the rules. They say nothing about how well new wording is understood. The locked set of Sprint 3E was scored before this change and was not used again.

## Limits

- Questions are linked to full lessons, 3 to 6 for each, and none to summaries. A quiz started from a summary is about the subject.
- "Next idea" does nothing on a full lesson, which is one page. The app says what to say instead.
- The place is the lesson, and not the sentence that was being read.
- Speech cannot interrupt the app in the middle of a sentence. Commands are heard in the gaps.
- The course drafts in `docs/content-drafts/` were read as evidence only. Nothing from them was imported.
