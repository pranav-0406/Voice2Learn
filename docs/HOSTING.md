# Hosting Voice2Learn as a website: release checklist

Nothing has been published. This describes what the code is ready for, how that was checked on one laptop, and what is still in the way.

## Two different things

| | Demo on a laptop | Hosted website |
|---|---|---|
| Address | `http://127.0.0.1:8000` | `https://…` |
| Where speech becomes words | On the learner's own computer | **On the server.** The learner's voice travels over the internet to it |
| Works without internet | Yes | No |
| What the sign-in page says | "This computer turns your voice into words. No recording is kept or sent anywhere." | "Your voice is sent to (address), which turns it into words. It keeps no recording." |

A static host such as GitHub Pages is not enough. Recognising speech, checking answers and storing progress need the Python server.

## How a hosted copy is put together

One FastAPI process serves the built pages and the API from one address, so there is no cross-origin setup. A reverse proxy in front of it holds the HTTPS certificate.

```
browser  --HTTPS-->  reverse proxy  --HTTP, same machine-->  uvicorn 127.0.0.1:8000  -->  SQLite file
                                                                    |
                                                              Whisper, on the CPU
```

Settings for the server process:

| Setting | Value | Why |
|---|---|---|
| `VOICE2LEARN_SECRET_KEY` | A long random text, from the host's secret store | Signs the sessions. Without it, a key is made in a local file, and a new disk signs everybody out |
| `VOICE2LEARN_DATABASE_PATH` | A folder that is kept and backed up | It holds every learner's progress |
| `VOICE2LEARN_WEB_FOLDER` | The `dist` folder, if it is not `frontend/dist` | |
| `VOICE2LEARN_API_DOCS` | `false` | Hides the interactive API pages |
| `VOICE2LEARN_CLOUD_AI` | Leave unset | Nothing goes to a third company |
| `VOICE2LEARN_STT_CONCURRENCY`, `VOICE2LEARN_STT_QUEUE` | 1 and 4 at first | See the limits below |

Start **one** worker. The speech queue and the limit on sign-in attempts are kept in the memory of one process, so two workers would double both, and each loads its own model.

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 --proxy-headers
```

A proxy needs little. For example, with Caddy, which gets a certificate by itself:

```
your-address.example {
    request_body {
        max_size 5MB
    }
    reverse_proxy 127.0.0.1:8000
}
```

This example has not been run. The proxy must not log request bodies, and must wait at least 60 seconds for a reply, because speech can wait in the queue.

## Checked here, on the built app

**Status, 25 December 2026:** all 5 checks passed.

`npm run test:production` in `frontend` builds the pages, starts one server on this computer with a new database, and runs these checks:

- A session by voice, from sign-in to sign-out, under the page's own security policy, without a refused file and without a request to another address.
- Reloading a page inside the app works. A wrong file or API address gives 404, and files outside the pages folder cannot be read.
- Files whose names change with their content are kept by the browser. API replies are marked `no-store`.
- The built code names no other server.
- On an address without HTTPS, the page explains that voice needs https, and ordinary sign-in works.

Other tests cover the limits: uploads above 4 MB are refused while they arrive, sound longer than 60 seconds is refused, a full queue answers "busy" with a time to wait, and someone who disconnects leaves the queue. The page repeats only the recognition of a recording, and never an action that writes something.

## What a server needs

Measured on this laptop's CPU with Whisper `small`, int8:

- A short command takes **2.3 to 3.6 seconds** to recognise, and up to 10 when the laptop is busy.
- One recording is recognised at a time. With four waiting, the last one waits about 10 to 15 seconds. **This suits a few learners at a time, not a class of forty.** This is worked out from the single times. No load test was run.
- Disk: about 464 MB for the model, plus the Python packages.

## Before anyone outside uses it

- [ ] HTTPS with a real certificate. Browsers allow the microphone only on https or on the same computer.
- [ ] `VOICE2LEARN_SECRET_KEY` set, and API docs off.
- [ ] Backups of the database, and one restore tried.
- [ ] Download the speech model on the server on purpose. The app never does it.
- [ ] A load test on that machine, with the number of learners expected at once.
- [ ] A real microphone on a phone, a tablet and a school laptop, in Chrome, Edge and Safari.
- [ ] A person responsible for privacy agrees with the text about voice on the sign-in page.
- [ ] A way back: keep the last working build and a copy of the database.

## What still blocks a public release

1. **Consent.** The learners are children. Sending their voices to a server needs consent from parents and the school, and a privacy notice. The sign-in text is a start, and not legal consent.
2. **A 4-digit PIN is weak on the open internet.** Attempts are limited in memory only, and anyone can create an account. A public site needs school accounts, or at least an invitation code.
3. **No way for a learner or parent to delete the account** from the app.
4. **SQLite and one process** suit one school at most.
5. **Real voices are untested,** above all children's voices, Indian accents, stuttering and classrooms.
