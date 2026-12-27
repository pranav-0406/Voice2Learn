# Record of changes

Newest first. Each entry says what changed, why, and how it was checked. Test results are in [TESTING.md](TESTING.md).

## 27 December 2026: liquid pictures and more to do

The owner found the first version too plain, disliked the dotted pictures, and asked for more features and a fluid look that ordinary computers can run.

| Change | Why | Files |
| --- | --- | --- |
| Pictures made of moving ice, water and mist, and water along the bottom that voices move | Replaces the dots | `web/matter.js`, `web/style.css` |
| 19 exact drawings that grow with the explanation | Maths needs exact lines | `web/diagrams.js`, `server/lessons/mathematics.txt` |
| Topics: all lessons as tanks that fill with progress, by voice or click | Shows what there is and how far the learner is | `web/app.js`, `server/tutor.py` |
| Revision that brings questions back at growing gaps | Practice is spread over days | `server/revision.py`, `server/tutor.py` |
| Speed, four voices, word size and still pictures, by asking or in Settings, kept for each learner | Learners differ | `server/settings.py`, `server/session.py` |
| Printing, and a file of all answers for a spreadsheet | Teachers keep records | `web/progress.*`, `server/main.py` |
| Lesson maker with a check for invented facts | Opens the app to any curriculum | `server/maker.py`, `web/lessons.*` |
| Quality that drops by itself on a slow computer | 12 pictures a second became 29 without a graphics chip | `web/matter.js` |

| Problem found | Fix |
| --- | --- |
| "Teach me about sea turtles" during a quiz was treated as chat | A lesson asked for by its name opens at any time |
| "What topics are there" sometimes started a random lesson | The model now has examples of asking for a list |
| The page was cut off sideways on a phone | The top row wraps |
| Water covered the words on a phone | The water line follows the page as it scrolls and grows |

The screens were reviewed with the `unslop` and `unslop-anything` design skills. The second one's automatic scan of `web/` found nothing. Looking at the screens led to smoother picture edges, a colour for each subject in Topics, less repeated text and a shorter lesson maker page.

## 27 December 2026: Voice2Learn started again

The first app understood speech by comparing it with a list of commands, needed a command chart, and used the browser's flat voice. Its owner asked for a fresh start. Nothing from the first app's code was reused. Its lesson topics were rewritten for listening.

### Added

| Change | Why | Files |
| --- | --- | --- |
| A local language model works out what the learner means | Learners can speak normally, with no command list | `server/mind.py`, `server/matching.py` |
| A tutor that teaches, asks, hints, explains again and changes topic | It should feel like a teacher, not a menu | `server/tutor.py` |
| A natural voice that runs on the laptop | The old voice sounded robotic | `server/voice.py` |
| Listening that allows thinking pauses and interruptions | Learners were cut off or not heard | `server/ears.py`, `server/session.py`, `web/ear.js` |
| 24 lessons and 74 questions in plain text files | A teacher can edit them without programming | `server/lessons/`, `server/lessons.py` |
| Finding weak subjects and topics with Bayesian Knowledge Tracing | Requested by the owner | `server/learner.py` |
| "Teach it back": the learner explains, the tutor says what was covered | Explaining shows understanding better than choosing A, B or C | `server/tutor.py` |
| A new page whose pictures are drawn with dots and follow the voice | The old page looked generic | `web/` |
| A progress page for parents and teachers, with the reason for each judgement and a delete button | Adults need to see and question the result | `web/progress.html`, `web/progress.js` |
| `setup.cmd` and `start.cmd` | Setting up and starting should not need typed commands | `setup.cmd`, `start.cmd` |

### Found and fixed while testing

| Problem | Cause | Fix |
| --- | --- | --- |
| A wrong spoken answer was sometimes reported as the right one | The language model saw the question and answered it itself | Match the learner's words first, and hide the question from the model |
| The app missed a clear "hello" after a long silence | The speech detector drifts during silence | Reset it every two seconds of quiet |
| One reply took 6.8 seconds | Old sentences were still being voiced | One queue, and cancel sentences that are no longer needed |
| "The one about angles" could open the wrong lesson | Common words counted as much as rare ones | Rare words now count for more |
| The question vanished when a hint appeared | One heading was used for both | The question stays above the hint |
| "Yes" was ignored if said while "Shall we carry on?" was still playing | It was taken for a listener's "mm-hmm" | "Yes" to a question is now an answer |
| Globes and other pictures looked like plain ovals | Their shades were too close together | Shades are spread out before drawing |
| The message about a missing model disappeared at once | The conversation started by itself when the microphone was already allowed | It now waits for a press if something is missing |
