# Voice2Learn

A tutor you talk to. It teaches a short lesson, asks questions, listens to ordinary speech and works out which topics a learner needs to practise. Everything runs on one Windows laptop, without the internet or a paid service.

There are no commands to learn. "Could you say that more simply?", "hang on, what's a particle?", "I think it's the second one" and "actually, can we do maths?" all work.

## Set up

You need Windows, Python 3.11 or newer, [Ollama](https://ollama.com), about 5 GB of free disk space, and the internet for the first setup only.

Double-click `setup.cmd`. It creates a private Python environment here and downloads three models:

| Part | Model | Size |
| --- | --- | --- |
| Understanding | `gemma3:4b`, run by Ollama | 3.3 GB |
| Hearing | Whisper `small`, run by faster-whisper | 0.5 GB |
| Speaking | Kokoro 82M | 0.35 GB |

## Start

Double-click `start.cmd`. The page opens at <http://localhost:8420>. The first start can take half a minute while the models load. Close the black window to stop the app.

Allow the microphone when the browser asks. Every step also works by typing or clicking.

## What it does

- Teaches 24 lessons in science, maths, English and social science, with 74 questions. Another 12 science lessons are drafts for a teacher to check.
- Answers questions about the lesson, explains again in other words, and stops talking when interrupted.
- Gives a hint and a second try after a wrong answer.
- Lets the learner teach a topic back, and says which ideas they covered.
- Waits longer for a learner who speaks slowly, and learns how long from their own pauses.
- Remembers each learner's place and suggests their weakest topic first.
- Brings questions back after 1, 2, 4 and more days, so that they are remembered.
- Shows every topic as a tank that fills as the learner gets to know it. Open **Topics**, or ask what there is.
- Changes its speed, voice, word size and movement when asked, or in **Settings**.
- Turns a teacher's own text into a draft lesson, which the teacher checks and adds.
- Shows a parent or teacher which subjects and topics look weak, and which answers led to that. Open **Progress**. It can be printed, or saved for a spreadsheet.

## Settings

Set these as environment variables before starting.

| Name | Meaning | Default |
| --- | --- | --- |
| `V2L_PORT` | Port of the page | `8420` |
| `V2L_DATABASE` | File that holds learners and answers | `data/learners.db` |
| `V2L_MODEL` | Ollama model | `gemma3:4b` |
| `V2L_OLLAMA` | Address of Ollama | `http://127.0.0.1:11434` |
| `V2L_WHISPER` | Whisper model | `small` |

## Privacy

The app listens only on this computer. Speech is turned into text in memory and never saved. The database holds first names, answers and progress, and **Progress** has a button that deletes a learner. Make a login there so that children cannot open it. The first person to do so is in charge and can add parents, who see only their own children, and teachers, who see only their class. If a PIN is forgotten, close the app and run `.venv\Scripts\python -m server.logins` from this folder.

If a child says that they are hurt or unsafe, the tutor gives a fixed reply with the child helpline number, 1098. It can miss things, and it tells nobody, so an adult should be nearby.

## More

- [How it works](docs/DESIGN.md), with the reasons and the limits
- [Record of changes](docs/CHANGES.md)
- [Changes of 28 December, for checking](docs/VERIFY.md)
- [Adding a lesson](docs/LESSONS.md)
- [Testing](docs/TESTING.md), with the latest results
