# How Voice2Learn works

The first app matched speech against a list of commands. This version was started again from nothing around one idea: the learner talks normally, and the app has to do the work of understanding.

## One turn of the conversation

1. The browser sends the microphone's sound to the app on the same laptop (`web/ear.js`, `server/session.py`).
2. A small speech detector finds where the learner starts and stops. A pause of 1.3 seconds ends a turn, so thinking time does not cut a sentence off (`server/ears.py`).
3. Whisper writes the words down. It starts after half a second of quiet, so the text is usually ready when the pause ends.
4. The local language model decides what the learner wants: continue, explain again, answer the quiz, change topic, and so on (`server/mind.py`).
5. Ordinary code decides what happens next: which question comes, whether the answer is right, and what is saved (`server/tutor.py`).
6. Kokoro speaks the reply sentence by sentence, and the picture and words on the screen follow the voice (`server/voice.py`, `web/app.js`).

## Decisions and their reasons

**The language model understands, and code decides.** A small model can misread a sentence or invent a fact. It therefore never marks an answer or saves progress. It picks from a short list of meanings, and rules take over. Lessons, right answers, hints and reasons are written by hand.

**A quiz answer is matched without showing the model the question.** With the question in view, the model tended to report the correct answer in place of what the learner had said. The app now looks first for a letter, a position or the choice's own words. The model is asked only if that fails, and it sees the choices alone.

**When unsure, ask.** If the match is weak, the tutor asks "Is that your answer?" before marking.

**The learner can interrupt.** The voice gets quieter as soon as the learner seems to speak, then stops once real words are recognised. Words that repeat what the tutor just said are treated as its own echo.

**One voice queue.** Sentences are made in order, and those no longer needed are cancelled. Before this, old sentences could delay a new reply by several seconds.

**Dots for pictures.** The first lesson says matter is made of particles, so every picture is made of the same 620 dots. They form ice, water and air, then a camel, a globe or a number. The page has a flat colour for each subject. The type is Bahnschrift, which comes with Windows.

## Finding a weak subject

The app uses Bayesian Knowledge Tracing, a published method for tutoring systems (Corbett and Anderson, 1994). For each topic it keeps the chance that the learner knows it, and updates that after every first try.

| Assumption | Value |
| --- | --- |
| Knows a topic before any answer | 30% |
| Learns it between two questions | 12% |
| Guesses right without knowing | 1 in 3, because there are three choices |
| Slips although they know it | 10% |
| Guesses right after a hint | 50% |
| Teaching back well without knowing | 20% |
| Teaching back badly although they know it | 30% |

A topic needs 3 answers and a subject needs 4 before the app judges it. Below 60% is "needs practice", and 85% or more is "strong". A subject averages its topics, and topics with more answers count for more. The second try after a wrong answer is not counted.

The method was chosen over a trained neural network because it works from the first few answers, needs no pupil data, and lets a teacher see exactly why a topic was called weak.

**These values are assumptions, not measurements.** They have not been fitted to real learners, so there is no accuracy figure. With consent and enough answers, they could be fitted, then tested on learners who were left out.

## Limits

- Speech was tested with synthetic Windows voices. Real children, accents, noisy rooms and laptop speakers still need testing.
- Names are often spelled wrongly. The learner can correct a name by speaking, typing or choosing from the list.
- The tutor's own explanations come from a small language model and can be wrong. It is told to stay with the lesson.
- "Teach it back" checks which ideas were mentioned. It can miss an idea that was put in unusual words.
- Speech and lessons are in English only.
- One laptop serves one learner at a time. There is no password.
