# Sprint 2.5 benchmark

A regression check for whole sessions: one synthetic learner gives several commands, so what the app learned from the first can help or harm the later ones. **Engineering evidence only.** Two adult American English Windows voices are not learners, and inserted pauses are not stuttering.

| File | Content |
|---|---|
| `manifest.json` | 16 sessions, 64 spoken steps, expected results. Frozen before either version was run |
| `results-2026-12-23.jsonl` | One line per step, first and only run: 64 steps × 2 voices × 2 versions |
| `summarise.py` | Prints the tables from a results file |

Each line holds the expected and actual selection and submission, the submitted answer, the transcript, whether recognition worked, time from the end of speech, number of transcriptions, and the learned pauses before and after.

- **Calibration** steps give the app something to learn from. **Evaluation** steps are counted.
- **Wrong action:** something was selected or submitted that nobody asked for.
- **Nothing done:** the request was refused or lost, so the learner must repeat.
- A test that "passes" only means the step ran. Correctness is in the results file.

## Settings

| | |
|---|---|
| Manifest sha256 | `daa3783fa0dbbe938b35bb42a3c0ef68576f53c94054ae98d27c956323b36309` |
| Source, sha256 over sorted file hashes of `frontend/src` and `backend/app` | Sprint 2 `42acb6e1…`, Sprint 2.5 `555c0cd4…` |
| All 68 sound files joined, sha256 | `0561b5d9…` |
| Computer | Ryzen 7 8745HX, Windows 11, Chrome, no other work planned during the run |
| Speech model | faster-whisper 1.2.1, `small`, int8, CPU, beam 1 |
| Order | One step at a time, versions alternating, 31.8 minutes |

Some documents were edited and one 4-second unit test was run in the first minutes of the measurement.

## One scoring mistake

After "yes" the question closes, so no option is shown as selected, and the runner scored the step as "nothing done". The results file shows that all four submitted the right answer once. The cases were frozen, so the published score keeps the mistake. Without it, each version has two fewer failures.

## Run it again

From `frontend`, with the two versions built as `playwright.bench.config.ts` explains:

```powershell
node e2e/make-speech.mjs "$env:TEMP\v2l-speech25" ../docs/benchmarks/sprint-2-5/manifest.json
```

Then run `npx playwright test -c playwright.bench.config.ts sessions --trace off` with the variables described there.

To change a case, add a new version in a new folder.
