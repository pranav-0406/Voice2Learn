# Sprint 3D: option order, spoken commands, scrolling and reading

25 December 2026. Local branch `feat/voice-interaction-and-quiz-engine`, started from the Sprint 3C commit `faf76da` and not pushed. No package was added and the database tables did not change.

**Evidence level.** Real server, real Chrome, temporary databases and synthetic learners. The words that the microphone "heard" were scripted, and browser speech was replaced by a recorder. No real microphone, speaker, child, Indian English speaker or person who stutters was involved.

## What was wrong, and what works now

| Before | Now |
|---|---|
| Always answering B was right for 35 of 77 questions (45.5%), and D for one | Each learner gets their own order of options. Over 77,000 synthetic presentations each fixed letter is right 22.7% to 26.4% of the time |
| The rules matched a list of short phrases. 93 of 200 independently written requests did the right thing | One table of 65 commands. On 150 unseen requests, 114 did the right thing, against 63 for the old rules |
| "Scroll down" was not possible by voice | Scroll by a step or a little, to the top, the end, the next section or paragraph, the question, an option, the chosen answer or the submit button |
| A lesson was read as one long text, and the microphone stayed closed until the end | It is read sentence by sentence. It can be paused, continued, repeated, slowed and moved by a paragraph, and it stops after each paragraph to listen |

Randomising the order removes a way to guess. It does not show that anyone learns more.

## How it is built

```
words ─▶ interpreter.py ─▶ command id ─▶ VoiceStatusBar.act()
           │ reads                          ├─ navigation, sign out, help
           ▼                                ├─ voice/reading.ts ─▶ voice/narration.ts ─▶ speech.ts
         intents.py                         ├─ voice/scroll.ts   (data-voice-target on the pages)
         (every command, its words,         └─ the page itself   (quiz, lesson)
          its screen, its help)
```

| Part | Before | After |
|---|---|---|
| Option order | As written in the question bank | `app/quiz/option_order.py`: a rank from a hash of learner, question and option words. Nothing is stored, so a reload, a second tab and a restart all show the same order |
| Grading | Compared with the stored position | `app/quiz/grading.py`: compares the option's words. A page that shows an older order cannot be graded against a newer one |
| Commands | Lists inside `interpreter.py`, and a second list for the language model | `app/voice/intents.py`: one table for matching, for the model's choices, for the current screen and for "what does submit mean?" |
| Reading | Two components with their own timers | `voice/narration.ts`: one state machine that knows the sentence it is at |
| Scrolling | None | `voice/scroll.ts`: moves the page or the open dialog. It never clicks and never moves keyboard focus |

**API.** `GET /api/quiz/next` returns the options in the learner's order. `POST /api/voice/interpret` also returns `request`, the words the command was taken from without what the learner took back. Nothing else changed.

## Decisions

| Decision | Instead of | Reason |
|---|---|---|
| An order from a hash | A stored order | No new table, and nothing to keep in step between tabs. The cost is that the order can never be changed for one learner alone |
| Some questions keep their order | Shuffling everything | "All of the above", ranges and lists such as "never, sometimes, always" stop making sense |
| Rules over a phrase table | A trained classifier or a language model | They work offline in milliseconds, and a refusal can be checked. The cost is that long, indirect wording is often missed |
| Near matches run only commands that are easy to undo | One threshold for all | "Summit answer" must not submit |
| The reading stops after each paragraph and listens | Listening while the app speaks | With laptop speakers the app would hear itself. That needs a test with real hardware first |
| Pausing cancels the sentence and reads it again | The browser's own pause | Some voices never continue after the browser's pause |

## Command understanding

An independent tester wrote both sets without seeing the code. They contain wording only, so speech recognition is not part of these numbers.

| Rules | Set 1, 200 requests | Set 2, 150 requests, unseen |
|---|---|---|
| Sprint 3C | 93 right (46.5%), 2 harmful | 63 right (42%), 1 harmful |
| New, first run | 122 right (61%), 1 harmful | **114 right (76%), 1 harmful** |
| New, after tuning on both | 187 right, 0 harmful | 138 right, 0 harmful |

The fair estimate for new wording is 76%. The last row only shows that the rules have not gone backwards. In set 2, short requests did well (45 of 50) and long, indirect ones did not (10 of 30). Indian English wording got 14 of 20. That is about word order and vocabulary, and says nothing about accents.

## Tests

| Check | Result |
|---|---|
| Backend tests, on a clean export of `eacdcfc` | 604 passed |
| Browser tests, on the same export, two at a time | 367 passed, 1 failed, 4 skipped (they need generated speech) |
| The failure | A real fault. A lesson question asked during "Say yes to submit it" switched the confirmation off while the card still asked for a yes. Fixed in `5c53096`, with a test |
| Browser tests that use the quiz, on a clean export of `5c53096` | 327 passed, 4 skipped |
| Lint, type check, production build | passed |

**Do the tests notice broken behaviour?** Each safeguard below was broken in a separate copy.

| Broken on purpose | Tests that failed |
|---|---|
| Options in their written order | 20 |
| Words that raise doubt are ignored | 12 |
| Any near match may act | 6 (none at first, so a test with six cases was added) |
| "Read just the question" counts as a refusal | 2 |
| A refused submission stays armed | 3 |
| Late speech callbacks are accepted | 1 |
| The learner is still heard after speaking | 1 |
| Asking for the options again starts over | 1 |
| A voice that never ends is not given up | 1 (none at first: the test jumped ahead before the voice had started) |
| The height of the reading bar is not published | 1 (none at first, so a test about focus behind the bar was added) |

## Accessibility and screens

Checked in Chrome at 320, 390, 768, 1366 and 1920 pixels, at 400% zoom, with text at 200%, in high contrast and with reduced motion, by automated tests and by looking at screenshots.

- Nothing that was asked for ends up behind the voice bar or the reading bar. Focus on those bars does not move the page.
- What a request shows is marked with an outline, also with reduced motion.
- Every spoken control has a button, and the buttons can be reached and used with the keyboard.
- Twelve findings from an independent review were fixed, for example a voice status squeezed to one letter per line on wide screens.

Not done: a screen reader, a phone and a switch device. The Unslop pass was not run on the reading bar. The screens were reviewed by eye.

## Limits and known bugs

- **Long, indirect requests** are often answered with a question instead of an action.
- **Interrupting a reading** works only in the pause after each paragraph, or with the button.
- **Three older faults remain:** the dots that show progress through a chapter are 9 pixels wide, the Stop Speech button switches itself off while it has focus, and the microphone dialog does not close with Escape or return focus.
- **A wrong lesson answer.** "What time is the bus?" is answered with a lesson about trade, because the search finds "bus" inside "Columbus". This is fixed in Sprint 3E.
- **No explanations.** `explanation` and `hint` are empty for all 77 questions, so the app says that it has none.
- **Performance.** Interpreting a sentence took 0.1 ms at the median, 50 ms at the 95th percentile and 115 ms at most, over the 350 test sentences on the development laptop. No load test was made.

## Run it

From `backend`:

```powershell
$env:STT_PROVIDER='local'; $env:GROQ_API_KEY=' '; $env:VOICE2LEARN_GROQ_API_KEY=' '; $env:VOICE2LEARN_DATABASE_PATH="$env:TEMP\v2l-test.sqlite3"; .\.venv\Scripts\python.exe -m pytest tests -q
```

```powershell
.\.venv\Scripts\python.exe -m app.tools.option_order_report
```

From `frontend`:

```powershell
npx playwright test narration narration-state voice-scroll mobile-voice quiz-order spoken-requests --workers 2 --trace off
```

## Commits

| Commit | Content |
|---|---|
| `4a7136a` | Option order and grading |
| `6b8ead5` | Command table and rules |
| `eacdcfc` | Scrolling, reading controls and layout fixes |
| `5c53096` | Confirmation stays while a learner asks something else |
| The commit with this file | This report, the handoff notes and two stronger tests |

**Next:** Sprint 3E. The most valuable work is deciding reliably when a learner has finished speaking, a session that needs no touch after sign-in, and running offline by default.
