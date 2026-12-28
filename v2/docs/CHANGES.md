# Record of changes

Newest first. Each entry says what changed, why, and how it was checked. Test results are in [TESTING.md](TESTING.md).

## 28 December 2026: a quiz that cannot save the wrong answer

Two reviews found faults in the quiz, the connection and the screen. [VERIFY.md](VERIFY.md) lists each fault, its fix and how to check it.

| Change | Reason | Files |
| --- | --- | --- |
| An answer is held, read back after "submit answer", and saved only after a separate yes | A misheard letter was marked at once | `server/tutor.py`, `server/session.py` |
| "B, no, I meant A", "not B, C" and "change it to A" follow the correction | The first letter won, even when it was refused | `server/tutor.py` |
| A yes that is early, late or unclear saves nothing and brings a new read-back | An old yes could mark an answer after a side question or a settings change | same |
| Once a question is marked, its buttons and words cannot answer the next one | "No, I meant A" changed the new question | `server/tutor.py`, `web/app.js` |
| "Open quiz" asks for the subject. "Give me the quiz" straight after a lesson starts that lesson's quiz. | Naming a subject opened a lesson | `server/tutor.py` |
| A subject said alone is listened to a second time if it was not understood | One test voice's "Maths" was written down as "Mother" | `server/session.py` |
| After a lost connection the question, tries, hint and held answer come back, and typed words stay in the box | They were lost | `server/main.py`, `web/app.js` |
| The tutor starts before the microphone question is answered. Shortcuts no longer start a lesson. | It stayed silent, and F5 started it | `web/app.js` |
| Buttons are replaced only when they change. The status and captions match what is happening. | Focus and taps were lost on every spoken line | `web/app.js`, `server/session.py` |
| New opening page and quiz colours, by Codex | Part of the work this started from | `web/` |

## 27 December 2026: logins for parents and teachers

| Change | Reason | Files |
| --- | --- | --- |
| Parents and teachers sign in with a name and a PIN on the Progress page. A parent sees only their own children. A teacher sees only their class, and can make lessons. | The owner asked for separate logins | `server/logins.py`, `server/main.py`, `web/progress.*` |
| The first person to make a login is in charge. They add the others, and tick the children each one may see. | Someone has to decide who belongs to whom, and a wrong guess would show a child's record to a stranger | same |
| Children have no login. They tell the tutor their name, as before. | A password said aloud is not secret, and some cannot type | |
| An answer in the exact words of a choice is no longer ignored | The app took it for its own voice coming back through the microphone, even when the learner spoke before that choice was read. Now only words that were playing during the turn can be an echo. | `server/session.py` |
| Only a parent of the child, or the person in charge, can delete a learner | A teacher should not erase a child's record | same |
| This replaces the single PIN. A PIN that was already chosen becomes a login named "Adult". | One PIN showed every child to every adult | `server/logins.py` |

Everything is on one computer, so a teacher sees only students who use that computer. Seeing them from another place needs a server, secure connections and stronger passwords, and none of that is built.

## 27 December 2026: keeping children safe

Until now the language model alone decided how to answer a child who said they were hurt, and nothing checked what it was about to say.

| Change | Reason | Files |
| --- | --- | --- |
| A child who says they are hurt, unsafe or want to die hears a reply written by hand. It tells them it is not their fault, to tell a trusted grown-up, and to call the child helpline on 1098 or 112 in an emergency. It does not say who that grown-up should be, because the trouble may be at home. | A small model must not improvise here | `server/safety.py`, `server/tutor.py` |
| A softer reply when only the model is worried, and another for sadness and bullying | The model is sometimes mistaken | `server/safety.py` |
| Adult subjects, weapons, drugs and swearing lead back to the lesson. Every sentence from the model is checked before it is spoken. | The instructions to a small model do not hold every time | `server/safety.py`, `server/tutor.py` |
| The tutor never asks for an address, phone number, school or secret, and tells a child who gives a number or address to keep it private | Privacy | `server/safety.py`, `server/tutor.py` |
| Those words disappear from the screen, and are not saved, logged or given to the tutor's reply | Someone else may use the computer | `web/app.js`, `server/tutor.py` |
| The child is told that a computer program cannot call anyone, and nobody is alerted | Whether a parent or teacher should be told is a decision for the owner | |

The word lists alone missed most sentences they had not been written for (they caught 2 of 15), so the model's second opinion matters. Without the model, only the lists work. The numbers are in [TESTING.md](TESTING.md).

## 27 December 2026: a review with two design skills

The screens were reviewed with [unslop](https://github.com/heydamir/unslop) at version 86c7e48, then the fixed screens with [unslop-anything](https://github.com/erkamyaman/unslop-anything) at version 2cb277b.

| Problem found | Fix | Files |
| --- | --- | --- |
| In a quiz, the question was small and the tutor's remark was large | The question stays in the large type. The remark is below it. | `web/app.js`, `web/style.css` |
| The links at the top were white on pale mist | The mist is thin there. The lowest contrast measured behind them, on one picture, is 8 to 1. | `web/matter.js` |
| Twelve drafts made Topics one very long column, and each said "Draft" | They have their own rows under one heading | `web/app.js` |
| A screen reader did not say that a lesson is a draft | It is in the button's name | `web/app.js` |
| It was not clear how to leave Topics | The button says "Close" while they are open | `web/app.js` |
| The conversation had no page heading for a screen reader | Added | `web/index.html` |
| Progress repeated "not enough answers yet" in bold, and offered a choice of one learner | Subjects without answers are quiet, and the choice appears from two learners | `web/progress.js` |
| The lesson maker's button touched the text above it | Space added | `web/style.css` |

The detector of unslop-anything found nothing in the code. Kept on purpose: the bold condensed lettering and the moving pictures, which the owner asked for.

## 27 December 2026: the best of the first app

The owner asked for the worthwhile work of the first Voice2Learn app to be brought into this one. The first app was only read, not changed. The ideas were written again to fit this app.

| From the first app | Here | Reason | Files |
| --- | --- | --- | --- |
| Learned pause length, "give me more time" | Yes | Slow speakers were cut off. The wait follows their second longest recent pause, from 1.3 to 3 seconds. Unfinished words get up to 2.7 seconds more. | `server/pace.py`, `server/session.py` |
| "Yes. No, wait" | Yes | It must not confirm an answer | `server/tutor.py` |
| Checking an answer before saving it | In a new form | The tutor already asks when unsure. Now "I said solid" removes a misheard wrong answer, and the next try counts as an answer after a hint. | `server/tutor.py`, `server/learner.py` |
| Spoken error messages | Yes | A learner may not look at the screen | `server/session.py`, `web/app.js` |
| Scrolling by voice | Yes | Topics is longer than the screen | `server/session.py`, `web/app.js` |
| PIN with waits after wrong tries | For adults only, and optional | A PIN said aloud is not a secret, and some learners cannot type | `server/pin.py`, `web/progress.*` |
| Textbook search | In a new form | Answers also use matching facts from the other lessons. Textbook files are not copied. | `server/tutor.py` |
| 12 draft Science lessons with 48 questions | Yes, marked Draft | No teacher has checked them, so the tutor says so and never suggests them. One wrong choice was removed from most questions, because this app uses three. | `server/lessons/science_drafts.txt` |
| Everyday test sentences | 96 of them | They only show that nothing broke | `tests/first_app_check.py` |
| Command rules and chart | No | Ordinary speech works | |
| Protection against counting an answer twice | Not needed | An answer is saved once, on the same computer, and never sent again | |
| Browser voice | Only when the voice files are missing | The new voice is more natural | |

| Problem found | Fix |
| --- | --- |
| "Open the full lesson on geometry" opened the spice travellers | School names for topics and corrections such as "no wait, geometry" are now understood |
| Turning the microphone off could leave a slow speaker's sentence unfinished | The page now tells the server, which ends the sentence |

## 27 December 2026: liquid pictures and more to do

The owner found the first version too plain, disliked the dotted pictures, and asked for more features and a fluid look that ordinary computers can run.

| Change | Why | Files |
| --- | --- | --- |
| Pictures made of moving ice, water and mist, and water along the bottom that voices move | Replaces the dots | `web/matter.js`, `web/style.css` |
| 19 exact drawings that grow with the explanation | Maths needs exact lines | `web/diagrams.js`, `server/lessons/mathematics.txt` |
| Topics: all lessons as tanks that fill with progress, by voice or click | Shows what there is and how far the learner is | `web/app.js`, `server/tutor.py` |
| Revision that brings questions back at growing gaps | Practice is spread over days | `server/revision.py`, `server/tutor.py` |
| Speed, four voices, word size and still pictures, by asking or in Settings, kept for each learner | Learners differ | `server/settings.py`, `server/session.py` |
| Printing, and a file of all answers for a spreadsheet | Teachers keep records | `web/progress.*`, `server/main.py` |
| Lesson maker with a check for invented facts | Opens the app to any curriculum | `server/maker.py`, `web/lessons.*` |
| Quality that drops by itself on a slow computer | 12 pictures a second became 29 without a graphics chip | `web/matter.js` |

| Problem found | Fix |
| --- | --- |
| "Teach me about sea turtles" during a quiz was treated as chat | A lesson asked for by its name opens at any time |
| "What topics are there" sometimes started a random lesson | The model now has examples of asking for a list |
| The page was cut off sideways on a phone | The top row wraps |
| Water covered the words on a phone | The water line follows the page as it scrolls and grows |

The screens were reviewed with the `unslop` and `unslop-anything` design skills. The second one's automatic scan of `web/` found nothing. Looking at the screens led to smoother picture edges, a colour for each subject in Topics, less repeated text and a shorter lesson maker page.

## 27 December 2026: Voice2Learn started again

The first app understood speech by comparing it with a list of commands, needed a command chart, and used the browser's flat voice. Its owner asked for a fresh start. Nothing from the first app's code was reused. Its lesson topics were rewritten for listening.

### Added

| Change | Why | Files |
| --- | --- | --- |
| A local language model works out what the learner means | Learners can speak normally, with no command list | `server/mind.py`, `server/matching.py` |
| A tutor that teaches, asks, hints, explains again and changes topic | It should feel like a teacher, not a menu | `server/tutor.py` |
| A natural voice that runs on the laptop | The old voice sounded robotic | `server/voice.py` |
| Listening that allows thinking pauses and interruptions | Learners were cut off or not heard | `server/ears.py`, `server/session.py`, `web/ear.js` |
| 24 lessons and 74 questions in plain text files | A teacher can edit them without programming | `server/lessons/`, `server/lessons.py` |
| Finding weak subjects and topics with Bayesian Knowledge Tracing | Requested by the owner | `server/learner.py` |
| "Teach it back": the learner explains, the tutor says what was covered | Explaining shows understanding better than choosing A, B or C | `server/tutor.py` |
| A new page whose pictures are drawn with dots and follow the voice | The old page looked generic | `web/` |
| A progress page for parents and teachers, with the reason for each judgement and a delete button | Adults need to see and question the result | `web/progress.html`, `web/progress.js` |
| `setup.cmd` and `start.cmd` | Setting up and starting should not need typed commands | `setup.cmd`, `start.cmd` |

### Found and fixed while testing

| Problem | Cause | Fix |
| --- | --- | --- |
| A wrong spoken answer was sometimes reported as the right one | The language model saw the question and answered it itself | Match the learner's words first, and hide the question from the model |
| The app missed a clear "hello" after a long silence | The speech detector drifts during silence | Reset it every two seconds of quiet |
| One reply took 6.8 seconds | Old sentences were still being voiced | One queue, and cancel sentences that are no longer needed |
| "The one about angles" could open the wrong lesson | Common words counted as much as rare ones | Rare words now count for more |
| The question vanished when a hint appeared | One heading was used for both | The question stays above the hint |
| "Yes" was ignored if said while "Shall we carry on?" was still playing | It was taken for a listener's "mm-hmm" | "Yes" to a question is now an answer |
| Globes and other pictures looked like plain ovals | Their shades were too close together | Shades are spread out before drawing |
| The message about a missing model disappeared at once | The conversation started by itself when the microphone was already allowed | It now waits for a press if something is missing |
