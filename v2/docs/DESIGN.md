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

**Hold, read back, then a separate yes.** Hearing is never certain, so an answer passes three gates. A choice is only held. "Submit answer" makes the tutor read it back. Only a clear yes in a new turn, spoken after the read-back was heard, saves it. The read-back never contains the word yes, and the tutor never says a command word for word, because the microphone can hear it.

**A hint for hearing only as a second try.** Whisper can be told which words to expect. With the four subjects as a hint it got 32 of 32 generated voices right, against 30 without. It also turned 6 of 12 breaths and knocks into subjects. The app therefore listens without the hint first, and tries again with it only when it heard one or two words that make no sense there. That gives 32 of 32, and 0 of 12.

**The learner can interrupt.** The voice gets quieter as soon as the learner seems to speak, then stops once real words are recognised. Words that repeat what the tutor just said are treated as its own echo.

**One voice queue.** Sentences are made in order, and those no longer needed are cancelled. Before this, old sentences could delay a new reply by several seconds.

**Pictures made of matter.** The first lesson says everything is made of solids, liquids and gases, so the page is too. Up to 1,500 particles move on the processor. The graphics chip draws them as one surface: ice, water or mist. A finished picture takes the smooth outline of its emoji, and flows into the next one. The bottom of the page is water, with waves as high as the voice. Code: `web/matter.js`.

**Exact drawings for maths.** Liquid is wrong for an angle or a bar chart. These are drawn as lines, and each step appears with the sentence that explains it. Code: `web/diagrams.js`.

**It slows itself down, not the computer.** Quiet pages draw 30 pictures a second. When drawing takes too long, the picture gets coarser in steps, then uses 700 particles. Without WebGL it shows the plain emoji. "Still" in the settings, or the reduced motion setting in Windows, stops all movement.

**Settings by asking.** "Can you speak slower?" is matched by a few word patterns, not the language model, so it works at once and cannot be mistaken for an answer. A sentence about snails or the speed of light does not match. The tutor then repeats the sentence that was cut off, in the new way.

**Revision at growing gaps.** A question comes back after 1, 2, 4, 8, 16 or 32 days. A right answer without a hint moves it to the next gap, and a wrong one back to 1 day. This is a simple Leitner scheme. The gaps are a sensible choice and have not been tuned with students. Code: `server/revision.py`.

**A teacher checks every made lesson.** The language model drafts a lesson from the teacher's own text. The app marks sentences in which more than half of the words, or any number, are not in that text. This finds some invented facts, not all of them, so nothing is used until a person adds it. Code: `server/maker.py`.

**Waiting as long as this learner needs.** A fixed wait is too short for some and slow for others. The app measures the pauses inside each learner's own sentences and follows the second longest of the last ten, so one long pause changes nothing. Only the lengths are kept. Code: `server/pace.py`.

**Safety before understanding.** Each sentence goes through `server/safety.py` before anything else. Word lists look first. The model then gives a second opinion, except on short answers such as "the second one", which stay fast. The replies are fixed text. The helpline number was checked on [a government page](https://wcdhry.gov.in/child-help-line-chl/) and must be checked again before real use. This is a safety net and not a detector to rely on: an adult must still be nearby.

**Logins without a password for children.** Each PIN is stored as a salted scrypt hash. After five wrong tries there is a wait that doubles, and a restart does not clear it. The server checks every request, so hiding a button is never the protection. A learner of somebody else gives the same answer as one who does not exist.

There are limits. A child can still say another child's name to the tutor, and would then see that child's topic map. The PIN does not protect the database file from someone who can open files on the computer.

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
