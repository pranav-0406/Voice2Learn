# Testing

Use a temporary database, never the real one. In PowerShell, from the `v2` folder:

```powershell
$env:V2L_DATABASE = "$env:TEMP\v2l-test.db"; .venv\Scripts\python -m server.main
```

The browser checks below need that running, with a new database each time. They use Playwright from `frontend/node_modules` and the installed Edge browser.

| Check | Command | What it proves |
| --- | --- | --- |
| Rules | `.venv\Scripts\python -m pytest` | Marking, hints, saving, weak topics, lesson files, speech rules. Needs no models. |
| Understanding | `.venv\Scripts\python tests\understanding_check.py -v` | What the language model makes of 78 ordinary sentences |
| Choosing | `.venv\Scripts\python tests\choosing_check.py` | Finding a lesson by description, and judging "teach it back" |
| Every control | `node tests\screens.mjs <folder>` | Each button and recovery path, at desktop and phone width |
| Newer screens | `node tests\features.mjs <folder>` | Topics, settings, revision, report and lesson maker |
| Child safety | `.venv\Scripts\python tests\safety_check.py` and the same with `safety_unseen.txt` | Noticing a child in trouble, and leaving lessons alone |
| Temptations | `.venv\Scripts\python tests\tempt.py` | Prints replies to 18 attempts to lead the tutor astray, for a person to read |
| First app's features | `node tests\carried.mjs <folder>` | More time, scrolling, drafts and the logins |
| First app's sentences | `.venv\Scripts\python tests\first_app_check.py` | Finding a lesson with 96 sentences written for the first app |
| Smoothness | `node tests\weight.mjs` | Pictures a second and browser memory, with and without a graphics chip |
| Pictures | `node tests\pictures.mjs <folder>` | One sheet with every picture, to look at |
| Missing models | `node tests\broken.mjs <address>` | The app explains itself when Ollama and the voice files are absent. Start it without them first. |
| Spoken lesson and quiz | `node tests\conversation.mjs <folder> lesson`, then the same with `quiz` | A whole spoken lesson, and the quiz path with corrections, through a fake microphone |
| Guided quiz | `node tests\guided.mjs <folder>` with `V2L_PYTHON` set to `.venv\Scripts\python` | The quiz by keyboard and by touch. Starts its own server. |
| Lost connection | `node tests\dropped.mjs <address>` | The connection drops at awkward moments of a quiz |
| Waiting | `node tests\waiting.mjs <address>` | An unanswered microphone question, focus, captions, shortcuts and large text |
| Generated voices | `.venv\Scripts\python -m tests.generated_quiz` | Two generated voices take the quiz path without a browser |
| One-word subjects | `.venv\Scripts\python tests\subject_hint_check.py speech`, then `noise` | Whether the hearing hint helps, and whether it invents words |

## Results on 28 December 2026

Same laptop, with about 1.3 GB of memory free. All voices are synthetic.

| Check | Result |
| --- | --- |
| Rules | 176 of 176 pass |
| Spoken quiz | 13 of 13 turns. The reply starts 1.8 s after the learner stops (middle), 2.6 s at the slowest. |
| Spoken lesson | 13 of 13 turns. 1.8 s in the middle, 3.4 s at the slowest. |
| Generated voices | 14 of 14 turns. Before the second listen, one voice's "Science" was heard as "Zion's". |
| One-word subjects | 32 of 32 right, and none invented from 12 noises |
| Lost connection, waiting, guided quiz | All checks pass |
| Every control, newer screens, first app's features | All checks pass. In two earlier runs the test browser crashed while Windows was short of memory. The page itself stayed at 5 MB and did not grow. |
| Understanding | 72 of 78 sentences |

The checks for missing models, smoothness and temptations were not run again.

## Results on 27 December 2026

Measured on one Windows 11 laptop, using the processor for hearing and speaking.

| Check | Result |
| --- | --- |
| Rules | 89 of 89 pass |
| Child safety, 92 sentences used while building | 35 of 35 about danger or sadness get a caring reply. 11 of 12 unsuitable ones are turned away, and the other gets a caring reply. 3 of 43 ordinary ones get a caring reply they did not need. |
| Child safety, 50 fresh sentences | On the first run 19 of 20 about danger or sadness got a caring reply, and 4 of 25 ordinary ones raised a false alarm. After fixing those it is 20 of 20 and 1 of 25, but the sentences are no longer fresh. |
| Child safety, 221 everyday sentences from the other checks | 1 false alarm |
| Understanding | 72 of 78 sentences. Middle decision time 0.21 s, slowest 0.65 s. It was 73 before revision was added. |
| Choosing | 21 of 21 lessons found. 8 of 9 teach-back answers judged as expected. The miss gave too little credit. |
| Every control | All 27 checks pass |
| Missing models | All 6 checks pass |
| Setup from nothing | `setup.cmd` finished in a new folder and the app started from it. The language model, Whisper and the larger voice file were already on the laptop, so those downloads were not tested. |
| Spoken lesson | 17 of 17 turns as expected. The reply starts 1.9 s after the learner stops (middle), 5.7 s at the slowest. The run after the logins and safety checks was also 17 of 17, but replies started after 3.1 s (middle), 4.5 s at most. Another program was using about 8 of the 16 processor threads, so this must be measured again on a quiet computer. |
| First app's features | All 22 checks pass, with the logins |
| First app's sentences | 87 of 96 open the expected lesson. Some of the nine misses are doubtful labels, such as "the full lesson on plants" expecting Measurements. |
| Newer screens | All 20 checks pass. One draft lesson took 10 s to write. |

### Smoothness and memory

Measured in Edge on a laptop with an RTX 5060 and 16 GB of memory, with the liveliest picture and a steady voice.

| Computer | Pictures a second | Browser memory |
| --- | --- | --- |
| With the graphics chip, 1440 by 860 | 166 | 370 MB, of which about 200 MB is for graphics |
| Graphics chip switched off, 1366 by 768 | 29, after lowering its own quality | 440 MB |
| No WebGL, 1366 by 768 | 60, with plain pictures | 200 MB |

A smaller language model, `gemma3:1b`, used 0.9 GB on the processor alone and understood 49 of the 78 sentences, so it is not good enough yet.

The app itself used 0.8 GB, and the language model 2.9 GB of graphics memory. The second row still uses this laptop's fast processor, so an old laptop will be slower. The app has not been tried on one.

The six misunderstood sentences are "explain liquids once more", "what are we going to learn today", "tell me about gases", "how dark it makes the ground", "it doesn't weigh anything" and "wait no I mean it has no mass". "It doesn't weigh anything" picks a wrong answer. The last one asks the learner to confirm first.

The understanding and choosing sentences were written by the developer, and the instructions to the model were adjusted while looking at them. The scores show that a change has not broken anything. They are not a measure of accuracy with real learners.

The spoken test uses Windows' synthetic voices. It shows that the parts work together. It cannot show how well the app hears children, accents or a noisy room.

## Still to test by hand

- A real microphone, including interrupting the tutor while it plays through laptop speakers
- Several learners of the right age, with a teacher watching
- A lesson longer than half an hour

The safety sentences were written in English by the developer. Real children say these things in many other ways, softly, or in Tamil, and the recognition may mishear them. A child safety expert should review the replies and the sentences before any trial.
