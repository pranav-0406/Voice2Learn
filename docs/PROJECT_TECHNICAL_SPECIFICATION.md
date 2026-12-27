# Voice2Learn architecture

The local installation runs a browser and one Python server on the same computer. The server serves the interface, handles speech recognition and reads and writes a SQLite database. For deployment on a separate machine, see [Hosting](HOSTING.md).

## How a request travels

```mermaid
flowchart TD
    A[Microphone] --> B[Browser detects a spoken turn]
    B --> C[FastAPI receives WAV audio]
    C --> D[Faster-Whisper produces text]
    D --> E[Screen and intent rules]
    K[Typed request] --> E
    E --> F[Page navigation]
    E --> G[Curriculum question]
    E --> H[Quiz selection and confirmation]
    G --> I[(SQLite)]
    H -->|Submitted answer| I
    I --> J[Text and browser speech]
    F --> J
    H -->|Choice readback| J
```

## Responsibilities

| Function | How it works | Boundary |
| --- | --- | --- |
| Sign-in | The server checks the nickname and PIN and issues a session token. | The learner chooses whether to start voice. Browser permission may require a click. |
| Capture | The browser compares microphone levels with recent room noise. It keeps a short audio buffer and recognises pauses. | A sound level cannot identify who spoke. |
| Recognition | The server limits incoming recordings, transcribes a temporary audio file and removes the file during cleanup. | Latency varies with hardware, utterance length and competing requests. |
| Interpretation | Rules match phrases, corrections, negations and the current page. | Recognising the words and choosing the right action are separate failure points. |
| Navigation | The resolver maps the requested subject, chapter or lesson to a valid in-app destination. | Ambiguous names can require a second turn. |
| Curriculum | Local word matching ranks relevant concepts and returns stored teaching material. | Sparse wording and unsupported topics can lead to clarification. |
| Reading | The browser uses a local English voice and pauses microphone capture during playback. | Spoken interruption depends on a listening gap. |
| Assessment | The quiz keeps the displayed choice order, reads back the selection and records attempts with identifiers. | A lost reply can require a lookup before the result is known. |
| Progress | Attempts inform points and difficulty. The current lesson or concept is stored independently. | Opening a page is evidence of navigation only. |
| Sign-out | The browser releases capture and closes the active session. | Device preferences can remain on a shared machine. |

## Evidence and scope

The current course is Class 6 Tamil Nadu State Board in English. A successful scripted journey establishes behaviour for those inputs. Evaluate microphone pickup, pronunciation, background noise and independent use with appropriate participants before making broader claims.

[Technology choices](TECHNOLOGY_DECISIONS.md) · [User manual](MANUAL.md) · [API](API_REFERENCE.md)
