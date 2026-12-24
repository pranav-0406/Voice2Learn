# Offline readiness

Sprint 2.5, 23 December 2026.

## Result

**After setup, the learner's whole path runs without internet:** sign-in, dashboard, lessons, quiz, voice commands, spoken feedback, progress and restart. Setup needs internet once.

## What needs internet

| Part | Fully offline | Internet once, at setup | Internet all the time |
|---|---|---|---|
| Sign-in, lessons, quiz, progress | ✓ | | |
| Curriculum answers | ✓ word matching in local text | | Only if a Groq key is set |
| Speech recognition | ✓ | Whisper `small`, about 464 MB | Only with `STT_PROVIDER=groq` |
| Spoken feedback | ✓ with a voice installed on the computer | A Windows voice, if none is installed | Only if the computer has no English voice |
| Assistant for free requests | ✓ simple rules | | Only if a Groq key is set |
| Local language model (optional) | ✓ | Ollama and its model | |
| Python and npm packages | ✓ | ✓ | |
| Analytics, tracking, external scripts | None found | | |

## Found and fixed

| Accidental dependency | Effect | Fix |
|---|---|---|
| `styles.css` imported a font from Google | A request on every page load, and a possible delay in drawing the page on a bad connection | Import removed. The page uses the computer's own font |
| Whisper asked `huggingface.co` about the model every time it was loaded, although it was already on the disk | A connection attempt on each start | The local copy is tried first. It downloads only if the model is missing |
| The voice picker preferred cloud voices | Spoken feedback silent offline | A voice on the computer is preferred |

**Visible change:** Manrope was the intended typeface. Without internet it was already replaced by the system font, and now that is always the case. To bring it back offline, add the font files to `frontend/public` with an `@font-face` rule. That needs a download, so it is left for the owner to decide.

## How it was tested

- **Browser** (`frontend/e2e/offline.spec.ts`): every request to anything except `localhost` and `127.0.0.1` is refused and recorded. A synthetic learner signs in, opens a lesson, answers by voice, confirms, opens progress and reloads. Attempts recorded: none.
- **Server** (`backend/tests/test_offline.py`): connections and name lookups for other computers raise an error. The same path runs, then the server starts again with the same database. Attempts recorded: none.
- **Real speech model:** Whisper was loaded and transcribed a synthetic clip with outside lookups refused. Sprint 2 tried `huggingface.co`. This version tried nothing. Both returned "option B".

The internet connection of the computer was not switched off, and nothing else on it was affected.

## Not tested

- A computer that has never had the model or packages installed.
- Really audible speech from a Windows voice with the network cable out. The tests check which voice is chosen, not the sound.
- Other browsers. Chrome was used. Chrome's cloud voices are the ones that need internet.

## Preparing a computer for offline use

1. Install the packages while online.
2. Start the app and say one command, so that Whisper is downloaded.
3. Check that Windows has an English voice under Settings, Time & language, Speech.
4. Leave the Groq key empty. `docs/PRIVACY_AUDIT.md` has a command that shows whether one is set.
5. Set `HF_HUB_OFFLINE=1` if you want a missing model to give an error instead of a download.
