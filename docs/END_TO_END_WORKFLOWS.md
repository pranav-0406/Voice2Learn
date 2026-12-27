# Session flow

## Start and listen

The learner signs in and chooses voice control. The browser asks for microphone permission and the server prepares recognition. A short buffer keeps the start of the utterance. The browser uses the room level and pauses to decide when to send audio.

1. The browser uploads a WAV clip to `POST /api/voice/transcribe`.
2. Faster-Whisper returns text and the server removes the temporary file. Speech that resumes while recognition is pending can trigger a new request for the longer phrase.
3. The browser sends the words and current page context to `POST /api/voice/interpret`. A page change can invalidate an earlier request.
4. The interface performs a supported action or asks for clarification. The microphone pauses during spoken feedback and resumes after playback if voice control remains enabled.

## Open a lesson and ask a question

A subject and chapter request goes through the local curriculum resolver. The browser opens the selected concept or full lesson. A question about the material is matched against stored titles and text. The assistant selects relevant sentences or key points and returns source metadata. It asks for more detail when the evidence is weak. A follow-up can use the current lesson as context.

## Choose, confirm and recover

A quiz loads from `GET /api/quiz/next` for the chosen subject. The browser matches spoken letters and answer text to the options in their displayed order. Selection changes the highlighted choice. Spoken submission starts a readback. An affirmative reply after the readback authorises `POST /api/quiz/answer`. An on-screen submit click sends the answer directly.

Each submission carries an attempt ID. If the response is lost, the client looks up the attempt with `GET /api/quiz/attempts/{attempt_id}`. A pending answer may still arrive, so the interface must distinguish an unknown result from a confirmed failure. A recovered result can then be displayed without grading the same attempt twice.

## Progress and sign-out

The progress view reads saved attempts and scores. A separate active position supports returning to a lesson or concept. Signing out ends listening and removes the active browser session.

[Manual](MANUAL.md) · [Architecture](PROJECT_TECHNICAL_SPECIFICATION.md) · [API reference](API_REFERENCE.md)
