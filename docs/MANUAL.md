# Voice2Learn manual

Voice2Learn helps a Class 6 learner use spoken English to navigate lessons, listen to explanations and practise questions. It covers Science, Mathematics, English and Social Science from the Tamil Nadu State Board English-medium curriculum. It is designed for learners who can speak and find it difficult to use a keyboard, mouse or touchscreen.

## Start a session

1. Open the address shown by the local server. Create a student profile or sign in with your nickname and PIN. Enter the PIN on screen and keep it private.
2. Choose **Sign in and start voice**. Allow microphone access if your browser asks. For a session with keyboard or touch, use ordinary sign-in. You can turn on **Voice Control** later.
3. Wait for **Listening**. Say one short request and give the app time to respond. While the app reads aloud, it pauses the microphone. **Stop Speech** interrupts playback. **Stop Voice** ends listening.
4. Keep the page visible. After a reload, a hidden tab or an expired session, you may need to start voice again.

## Learn by voice

| Goal | Try saying | What to expect |
| --- | --- | --- |
| Find a topic | “Open Science chapter two” | The chapter opens at its first available concept. |
| Hear a longer lesson | “Full lesson on plants” | A matching full lesson opens. If several match, choose from the suggestions. |
| Listen at your pace | “Read lesson”, “pause”, “repeat”, “speak slower” | Give a command in a listening gap. |
| Ask about the syllabus | “What is a solid?” | The app looks for a matching passage and identifies its source when available. |
| Practise | “Open maths quiz” | A question appears for the named subject. You can also use the subject controls on the quiz page. |
| Check the options | “Read question”, “read option B” | Reading leaves the choice unchanged. |
| Choose and correct | “Option B”, then “option C” | Check the highlighted answer before submitting. |
| Send an answer | “Submit answer”, then “yes” | Wait for the readback first. Say “no” to change the answer. The on-screen submit button sends the choice directly. |
| Review | “Explain again”, “next question”, “show my progress” | Review feedback, continue practice or check your saved results. |
| Finish | “Sign out”, then “yes” | The session ends and listening stops. |

## When something goes wrong

- **No reply.** Check that the page is visible, the microphone is allowed and the bar says Listening. Try a specific command such as “show my progress”. Use the microphone settings to adjust sensitivity. Repeated speech or nearby conversations can delay recognition.
- **No sound.** Check for an installed English reading voice. Text remains available. Use the browser’s audio settings if playback is blocked.
- **Wrong choice.** Select a different option before confirming. If the app is already sending the answer, wait for its status. “Try again” checks for a saved attempt after a lost reply.
- **Wrong lesson.** Name the subject and chapter number. “Continue my lesson” returns to the lesson or summary, without a saved sentence position.
- **Shared computer.** Sign out before handing it to another learner. Use a separate browser profile for private sessions.

## Operator guide

Follow [Offline setup](OFFLINE_READINESS.md) to install dependencies, download the speech model and build the interface. Start the server in the backend folder with the project environment active.

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open [the app](http://127.0.0.1:8000) and [readiness information](http://127.0.0.1:8000/api/health). Check the speech state and lessons separately. A ready server alone cannot verify the physical microphone, speaker or recognition of a particular learner.

Use a disposable profile for demonstrations. Rebuild the frontend after interface changes, restart the server after backend changes and refresh the browser. The port in the address must match the server you started.

See [Architecture](PROJECT_TECHNICAL_SPECIFICATION.md), [Technology choices](TECHNOLOGY_DECISIONS.md) and [Session flow](END_TO_END_WORKFLOWS.md) for the engineering details.
