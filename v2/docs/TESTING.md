# Testing

Use a temporary database, never the real one. In PowerShell, from the `v2` folder:

```powershell
$env:V2L_DATABASE = "$env:TEMP\v2l-test.db"; .venv\Scripts\python -m server.main
```

The browser checks below need that running, with a new database each time. They use Playwright from `frontend/node_modules` and the installed Edge browser.

| Check | Command | What it proves |
| --- | --- | --- |
| Rules | `.venv\Scripts\python -m pytest` | Marking, hints, saving, weak topics, lesson files, speech rules. Needs no models. |
| Mishearing | `.venv\Scripts\python tests\hearing_check.py` | How often spoiled computer voices are heard as another choice. See [MISHEARD.md](MISHEARD.md). |
| Fairness | `.venv\Scripts\python tests\fairness_check.py compare docs\data\hearing.csv` | Wrong "weak" labels among simulated students, before and now |
| Understanding | `.venv\Scripts\python tests\understanding_check.py -v` | What the language model makes of 78 ordinary sentences |
| Choosing | `.venv\Scripts\python tests\choosing_check.py` | Finding a lesson by description, and judging "teach it back" |
| Every control | `node tests\screens.mjs <folder>` | Each button and recovery path, at desktop and phone width |
| Newer screens | `node tests\features.mjs <folder>` | Topics, settings, revision, report and lesson maker |
| First app's features | `node tests\carried.mjs <folder>` | More time, scrolling, drafts and the PIN |
| First app's sentences | `.venv\Scripts\python tests\first_app_check.py` | Finding a lesson with 96 sentences written for the first app |
| Smoothness | `node tests\weight.mjs` | Pictures a second and browser memory, with and without a graphics chip |
| Pictures | `node tests\pictures.mjs <folder>` | One sheet with every picture, to look at |
| Missing models | `node tests\broken.mjs <address>` | The app explains itself when Ollama and the voice files are absent. Start it without them first. |
| Spoken lesson | `node tests\conversation.mjs <folder>` | A whole spoken lesson and quiz through a fake microphone |

## Results on 27 December 2026

Measured on one Windows 11 laptop, using the processor for hearing and speaking.

| Check | Result |
| --- | --- |
| Rules | 89 of 89 pass |
| Understanding | 72 of 78 sentences. Middle decision time 0.21 s, slowest 0.65 s. It was 73 before revision was added. |
| Choosing | 21 of 21 lessons found. 8 of 9 teach-back answers judged as expected. The miss gave too little credit. |
| Every control | All 27 checks pass |
| Missing models | All 6 checks pass |
| Setup from nothing | `setup.cmd` finished in a new folder and the app started from it. The language model, Whisper and the larger voice file were already on the laptop, so those downloads were not tested. |
| Spoken lesson | 17 of 17 turns as expected. The reply starts 1.9 s after the learner stops (middle), 5.7 s at the slowest. |
| First app's features | All 18 checks pass |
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
