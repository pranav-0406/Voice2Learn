# Sprint 3B: visible voice feedback on phones and hands-free recovery

25 December 2026. Local branch `feature/voice2learn-hands-free`, not pushed. No package was added.

**Evidence level.** Layout was checked in real Chrome. Speech output, the microphone and the words heard were all supplied by the tests, on a temporary database with synthetic learners and no Groq key. No real phone, screen reader, voice or learner was involved.

## What was wrong and is now fixed

| # | Before | Now | Where |
|---|---|---|---|
| 1 | Phones hid all text in the voice bar, so questions and errors were only spoken | The message has its own row above the buttons | `VoiceStatusBar.tsx`, `styles.css` |
| 2 | The floating bar covered "Yes, Submit Answer" | On phones the bar and the menu take their own space at the end of the page, and the page knows their height | `styles.css` |
| 3 | On phones the "Listen" bar covered the menu. On a laptop the voice bar covered the Listen button | Neither is covered | `styles.css` |
| 4 | With the microphone on, the bar showed only "Listening", never the reply | State and message are separate, at every size | `VoiceStatusBar.tsx` |
| 5 | Replies from the lesson page, such as "this is the last idea", were only spoken | They are also shown | `ConceptViewer.tsx`, `speech.ts` |
| 6 | An error disappeared after about 0.2 seconds | It stays until the next message | `VoiceStatusBar.tsx` |
| 7 | If the browser accepted speech and never started it, the microphone stayed closed for good | After 5 seconds the speech is cancelled and listening continues | `speech.ts` |
| 8 | A refused microphone showed as on and "Retrying" | It shows as off, says why, and asks again only when the button is pressed | `useVoice.ts` |
| 9 | "Try again" reloaded the whole page on four screens, which turned the microphone off | Every page loads again in place, and the microphone stays on | `retry.ts`, all pages |
| 10 | The chapter list had no "Try again", and after a failure showed the last subject's chapters under the new subject | It has one, and the old chapters are hidden | `SubjectExplorer.tsx` |
| 11 | The dashboard's subject list ran off the side of the screen: 56 pixels too wide at 390 | It fits at every size tested | `styles.css` |
| 12 | A spoken PIN that matched no quiz option was shown and read back as "I heard: …" | It says "something that may be private" | `privacy.ts` |
| 13 | After a failed lesson, "next idea" was counted from the lesson before it | Ignored until a lesson is open | `ConceptViewer.tsx` |
| 14 | A failed page could be retried after another tab had signed in as someone else | It asks the learner to reload, and loads nothing | `retry.ts` |
| 15 | At 320 pixels with text at twice the size, the bar and menu covered the quiz options, and "Read question aloud" was pushed out of the card | When the two would fill half the screen, the menu moves to the end of the page. The card header wraps | `VoiceStatusBar.tsx`, `styles.css` |

## "Try again"

| Way | How |
|---|---|
| Voice | "try again", "retry", "reload the page" and close forms, matched exactly |
| Typing | A field beside the button on the failed page. It is checked in the browser, so it works when the server cannot be reached |
| Button | Same function as the other two |

- It exists only while a failure is on screen, so it cannot reach another page. Elsewhere the reply is "Nothing on this page needs to be loaded again, so I did nothing."
- One failure can be retried once. Two presses and a spoken request together make one load.
- "Don't try again" and "no, do not retry" do nothing. A language model is never allowed to return this command.
- It only repeats page loads. After a failed answer the page says it could not check whether the answer was saved, and "try again" opens a question. The answer is not sent again. As before, a lesson that opens saves the learner's place, once.
- A late result is dropped after the learner leaves the page or signs out. If the session has ended, the sign-in page opens.

## Screen readers and keyboard

- Only the message is announced. The state changes several times in each sentence, so it is no longer announced. The copy of the note in the quiz card is no longer announced a second time.
- A long message scrolls inside the bar, and can be reached and scrolled from the keyboard.
- When "Try again" disappears, focus moves to the page content.
- On short screens, such as 200% and 400% zoom, the menu moves to the end of the page and only the voice bar stays in view.

## Results

| Check | Result |
|---|---|
| Backend tests, 10 new | 340 passed |
| Browser tests, 40 new | 299 passed, 4 skipped (they need generated speech files and local Whisper) |
| Lint, type check, production build | passed |

At each size the tests moved keyboard focus to every control on the quiz confirmation, lesson, dashboard and failed-load pages, and on the progress page with a long message. They checked that nothing covered the control, that the message was fully in view, and that the page did not scroll sideways.

| Width x height | Stands for |
|---|---|
| 320 x 640, 390 x 844 | Phones |
| 768 x 1024 | Tablet |
| 1366 x 768 | Laptop |
| 683 x 384 | That laptop at 200% zoom |
| 320 x 256 | A 1280 pixel wide screen at 400% zoom |

Zoom was tested as the page size it produces, not with the browser's zoom control. Large text was tested at 320 x 640 with the page's base text size doubled and speech output failing. There, "submit this answer?" and "sign out?" stay separate questions, and "no" to one never answers the other.

Seven safeguards were removed on purpose. The tests caught six. The seventh, clearing old chapters, turned out to be unnecessary because the error already hides them, so it was deleted.

```powershell
npx playwright test mobile-voice retry --trace off
```

Run it from `frontend`. It takes about a minute.

## Screenshots

| Before, 390 | After, 320 | After, 390 |
|---|---|---|
| ![The voice bar covers the submit button and shows no text](review-assets/sprint-3b/before-quiz-390.png) | ![The quiz confirmation is readable above the buttons](review-assets/sprint-3b/quiz-confirm-320.png) | ![The sign-out question is readable](review-assets/sprint-3b/sign-out-390.png) |

Also in `review-assets/sprint-3b/`: [failed page](review-assets/sprint-3b/failed-390.png), [long message](review-assets/sprint-3b/long-message-320.png), [lesson](review-assets/sprint-3b/lesson-390.png), [tablet](review-assets/sprint-3b/quiz-confirm-768.png), [laptop](review-assets/sprint-3b/sign-out-desktop.png), [200% zoom](review-assets/sprint-3b/quiz-confirm-zoom-200.png), [high contrast](review-assets/sprint-3b/high-contrast-390.png).

## Remaining gaps

- There is no voice command to scroll. On a small phone the submit button can be below the visible part, but the question and "say yes or no" are always in the bar.
- Spoken "try again" needs the server, because the server turns speech into text. If the server cannot be reached, use the button or the typed field.
- Starting the microphone and signing in still need a press or typing, on purpose.
- Speech still cannot interrupt the app while it is talking.
- The PIN check looks for the words PIN, password and passcode, or for four or more digits alone. Other private words are still shown. A number of four or more digits that matches no quiz option is hidden too.
- An unfinished sentence is still shown as "I heard …", as before.
- The lesson source label is still hidden on phones.
- "Next chapter" failing asks the learner to say "next chapter" again. "Try again" does not repeat it, because the page itself has not failed.
- The high contrast button is not in the phone menu. This is older, and high contrast was checked in one screenshot.
- The automatic Unslop pass was not run. The screens were reviewed by eye from the screenshots.
