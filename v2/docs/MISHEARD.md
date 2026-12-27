# Answers that may have been misheard

An experiment on 27 December 2026. It uses computer voices and simulated students. It says nothing yet about real children.

## The problem

When a spoken answer was marked wrong, the app lowered its estimate of what the learner knows, even if it had misheard them. Someone whose speech is hard to recognise could be called weak in a topic they know.

## Has this been done before?

Partly, so the claim has to be narrow.

| Work | What it did | What is different here |
| --- | --- | --- |
| [Beck and Sison, 2004](https://www.ri.cmu.edu/publications/using-knowledge-tracing-to-measure-student-reading-proficiencies) | Put the recogniser's mistakes into knowledge tracing for a reading tutor. One constant rate for all words. The paper says there is no good way of knowing whether the student or the recogniser was at fault. | Each answer has its own doubt |
| [Kutti AI, 2026](https://arxiv.org/abs/2607.22377) | An offline voice tutor for children with visual impairment. It accepts answers that are close enough. | Kutti AI has no knowledge tracing |
| [Wang and Heffernan, 2013](https://link.springer.com/doi/10.1007/978-3-642-39112-5_19) | Partial credit in knowledge tracing (only a summary was read) | The credit here is for being heard, not for being partly right |

A short web search found no work that gives each spoken quiz answer its own doubt in knowledge tracing. That does not prove there is none. A proper literature search is needed before calling it new in a report.

## What was built

1. **A doubt for each answer.** Whisper reports how sure it is of its words. Two fitted numbers turn that into the chance that the app marked a different choice from the one the learner meant (`server/hearing.py`). Typed answers have no doubt.
2. **Asking first.** From 10% doubt the tutor asks "Is that your answer?" before marking, once for each question.
3. **A softer update.** With doubt *d*, a right answer is marked right with chance 1 − *d*, and a wrong one is marked right with chance *d*/2, because there are two other choices. These replace the guess and slip chances in Bayesian Knowledge Tracing. With no doubt the estimate is the same as before. At two in three, the answer changes nothing.
4. **No verdict on unclear answers.** A new student starts at 30%, which is already below the 60% line for "needs practice". Softer updates alone would therefore still call them weak. So unclear answers also count for less towards the three needed for a verdict, and the progress page can say "Not heard clearly".

Answers saved earlier are kept and treated as surely heard. The database gains one column.

## Does Whisper know when it is wrong?

366 quiz answers were spoken by eight Kokoro voices, four of them Hindi voices reading English. Each was used clean and spoiled in two of seven ways, which made 1,098 recordings.

| Sound | Recordings | No choice recognised | Choice recognised | Of these, the wrong one |
| --- | --- | --- | --- | --- |
| Clean | 366 | 30 | 336 | 3 (1%) |
| Noise | 112 | 12 | 100 | 2 (2%) |
| Start lost | 97 | 17 | 80 | 2 (2%) |
| End lost | 97 | 23 | 74 | 2 (3%) |
| Quiet | 94 | 17 | 77 | 4 (5%) |
| Loud noise | 117 | 28 | 89 | 12 (13%) |
| Muffled | 101 | 71 | 30 | 15 (50%) |
| Slow and muffled | 114 | 91 | 23 | 15 (65%) |

Muffled speech is the danger. The app gives Whisper the choices as a hint, and Whisper then tends to write one of them even when it cannot make out the words.

Whisper's sureness separates right from wrong well: 0.92 on voices left out of the fit, where 0.5 is useless and 1 is perfect. The doubts are roughly right, but not exact:

| Doubt given | Answers | Really misheard |
| --- | --- | --- |
| 0% to 2% | 483 | 3 (1%) |
| 2% to 5% | 131 | 2 (2%) |
| 5% to 10% | 65 | 3 (5%) |
| 10% to 20% | 45 | 15 (33%) |
| 20% to 40% | 48 | 14 (29%) |
| 40% to 100% | 37 | 18 (49%) |

## Is it fairer?

4,000 simulated students who know a topic and 4,000 who do not, for each kind of speech, answered five questions. Both methods heard the same recordings. "Some trouble" is noise and quiet speech. "Hard to hear" is the other five.

| Speech | Method | Knows it, called weak | Does not know it, called weak | Extra questions for each answer |
| --- | --- | --- | --- | --- |
| Clear | Before | 6.1% | 85.5% | 0 |
| Clear | Now | 5.1% | 83.9% | 0.05 |
| Some trouble | Before | 5.9% | 84.9% | 0 |
| Some trouble | Now | 4.0% | 83.5% | 0.09 |
| Hard to hear | Before | 16.8% | 81.1% | 0 |
| Hard to hear | Now | 7.2% | 81.2% | 0.30 |

For speech that is hard to hear, wrong "weak" labels fell from 16.8% to 7.2%, and real weaknesses were found as often as before. The gap between clear and unclear speakers shrank from 10.7 to 2.1 points.

There are only 809 recognised answers behind this. Drawing the questions again 60 times gave a fall of 4 to 16 points for hard speech, so the direction is firm and the size is not.

### Where the gain comes from

Hard speech, five questions:

| Method | Knows it, called weak | Does not know it, called weak |
| --- | --- | --- |
| Before | 16.8% | 81.1% |
| One average doubt for every answer, as in 2004 | 13.6% | 78.1% |
| Own doubt, without asking | 9.3% | 74.2% |
| Own doubt, and asking (built) | 7.2% | 81.2% |

Without asking, the new method misses more real weaknesses. Asking is what wins them back.

### Where it is worse, or helps little

- **Real weaknesses in clear speech:** 1.6 points fewer are found (83.9% against 85.5%).
- **After only three questions:** it calls fewer of the hard-to-hear students weak by mistake (15.4% against 28.8%), but gives no verdict for 25% of those who know the topic, against 19%. It finds 60% of real weaknesses, against 66%.
- **Students who guess well** (right half the time): 61.2% of real weaknesses found in hard speech, against 64.8%.
- **More questions:** three extra "Is that your answer?" in ten answers for hard speech, and one in twenty for clear speech. This could tire a child.
- **A doubt that means nothing:** with the doubts shuffled, almost all of the gain disappears (14.5% against 16.8%). So the method depends on Whisper's sureness being meaningful for real children, which is untested.

It kept its advantage when the doubt was twice or half its proper size, when students were careless or learned as they went, and when "yes" was misheard one time in four. All tables are in [data/comparison.md](data/comparison.md).

## Limits

- Computer voices are not children, and the spoiling is not a speech difference. Whisper may be sure and wrong for a real child.
- Only answers matched by letter, place or words were measured. When the language model matches an answer by meaning, its own mistakes are not in the doubt.
- The 10% line for asking was chosen after seeing these recordings. At 20%, hard speech gave 8.7% wrong labels and 0.20 extra questions.
- A first run of 78 recordings was thrown away because its muffling was too strong for Whisper to hear anything. It was softened before the methods were compared.
- "Yes" being misheard 5% of the time is a guess.
- The new step has rule tests, but was not tried in a full spoken conversation.

## What would settle it

With consent, record a few children answering quiz questions, and have a person write down what they meant. Then check whether the doubt table above still holds. That needs about as many answers as here, and no measure of what the children know.

## Run it again

```powershell
.venv\Scripts\python tests\hearing_check.py say $env:TEMP\v2l-voices
.venv\Scripts\python tests\hearing_check.py hear $env:TEMP\v2l-voices docs\data\hearing.csv
.venv\Scripts\python tests\fairness_check.py fit docs\data\hearing.csv
.venv\Scripts\python tests\fairness_check.py compare docs\data\hearing.csv
.venv\Scripts\python tests\fairness_check.py spread docs\data\hearing.csv
```

The first two take about 35 minutes together. The others take under a minute each and need no models.
