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
| Missing models | `node tests\broken.mjs <address>` | The app explains itself when Ollama and the voice files are absent. Start it without them first. |
| Spoken lesson | `node tests\conversation.mjs <folder>` | A whole spoken lesson and quiz through a fake microphone |

## Results on 27 December 2026

Measured on one Windows 11 laptop, using the processor for hearing and speaking.

| Check | Result |
| --- | --- |
| Rules | 38 of 38 pass |
| Understanding | 73 of 78 sentences. Middle decision time 0.27 s, slowest 0.87 s. |
| Choosing | 16 of 16 lessons found. 8 of 9 teach-back answers judged as expected. The miss gave too little credit. |
| Every control | All 27 checks pass |
| Missing models | All 6 checks pass |
| Setup from nothing | `setup.cmd` finished in a new folder and the app started from it. The language model, Whisper and the larger voice file were already on the laptop, so those downloads were not tested. |
| Spoken lesson | 17 of 17 turns as expected. The reply starts 2.2 s after the learner stops (middle), 3.7 s at the slowest. |

The five misunderstood sentences are "what are we going to learn today", "tell me about gases", "how dark it makes the ground", "it doesn't weigh anything" and "wait no I mean it has no mass". The fourth picks a wrong answer. The fifth asks the learner to confirm first.

The understanding and choosing sentences were written by the developer, and the instructions to the model were adjusted while looking at them. The scores show that a change has not broken anything. They are not a measure of accuracy with real learners.

The spoken test uses Windows' synthetic voices. It shows that the parts work together. It cannot show how well the app hears children, accents or a noisy room.

## Still to test by hand

- A real microphone, including interrupting the tutor while it plays through laptop speakers
- Several learners of the right age, with a teacher watching
- A lesson longer than half an hour
