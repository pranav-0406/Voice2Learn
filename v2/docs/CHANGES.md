# Record of changes

Newest first. Each entry says what changed, why, and how it was checked. Test results are in [TESTING.md](TESTING.md).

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
