# Voice2Learn development record

**Snapshot · 26 December 2026** · [Report and manual notes](REPORT_NOTES.md) · [Claude prompt register](CLAUDE_PROMPTS.md)

The table covers all 26 distinct commits reachable from the project’s named development branches at the snapshot. It excludes temporary agent checkpoints outside these branches. Each row describes a change at the time it was introduced. Later revisions can supersede earlier behaviour.

| Date | Commit | Scope | Change |
| --- | --- | --- | --- |
| 2026-10-16 | [f746e44](https://github.com/pranav-0406/Voice2Learn/commit/f746e44) | Main | chore: initialize Voice2Learn project |
| 2026-10-16 | [7f7f465](https://github.com/pranav-0406/Voice2Learn/commit/7f7f465) | Main | chore: create project structure |
| 2026-10-16 | [f103140](https://github.com/pranav-0406/Voice2Learn/commit/f103140) | Main | docs: add API contract and project status |
| 2026-10-17 | [77ecee8](https://github.com/pranav-0406/Voice2Learn/commit/77ecee8) | Main | feat: add FastAPI backend health endpoint |
| 2026-10-17 | [a62b6ae](https://github.com/pranav-0406/Voice2Learn/commit/a62b6ae) | Main | feat: add learning API and voice transcription |
| 2026-10-19 | [f94215f](https://github.com/pranav-0406/Voice2Learn/commit/f94215f) | Main | feat: integrate Voice2Learn voice and AI learning |
| 2026-10-21 | [6f0b1b5](https://github.com/pranav-0406/Voice2Learn/commit/6f0b1b5) | Main | Added curriculum materials and agent components. |
| 2026-10-21 | [d32f297](https://github.com/pranav-0406/Voice2Learn/commit/d32f297) | Main | Handled empty audio in transcription and adjusted the voice hook. |
| 2026-10-21 | [ebcf8da](https://github.com/pranav-0406/Voice2Learn/commit/ebcf8da) | Main | Updated transcription, voice feedback and provider tests. |
| 2026-10-22 | [82f8451](https://github.com/pranav-0406/Voice2Learn/commit/82f8451) | Classifier branch | feat(voice): add AI intent classification and speech controls |
| 2026-10-23 | [100b78d](https://github.com/pranav-0406/Voice2Learn/commit/100b78d) | Main | Revised audio capture, playback and voice state handling. |
| 2026-12-25 | `e11f4c9` | Local engineering | Add hands-free voice navigation, safe quiz answers and phone feedback |
| 2026-12-25 | `9040431` | Local engineering | Document the voice, privacy and phone work |
| 2026-12-25 | `faf76da` | Local engineering | Show the real quiz result after a lost reply or a second tab |
| 2026-12-25 | `4a7136a` | Local engineering | feat(quiz): randomise answer presentation safely |
| 2026-12-25 | `6b8ead5` | Local engineering | refactor(voice): improve intent resolution |
| 2026-12-25 | `eacdcfc` | Local engineering | feat(voice): add screen scrolling and reading controls |
| 2026-12-25 | `5c53096` | Local engineering | fix(quiz): keep the confirmation when a learner asks something else |
| 2026-12-25 | `61ec988` | Local engineering | docs: report Sprint 3D and strengthen two tests that missed broken behaviour |
| 2026-12-26 | `949c94b` | Local engineering | feat(voice): read longer requests with the screen, and stay offline by default |
| 2026-12-26 | `605775b` | Local engineering | feat(voice): make a whole session hands-free after sign-in |
| 2026-12-26 | `d6208a0` | Local engineering | docs: report Sprint 3E with the locked evaluation |
| 2026-12-26 | `dacf5fa` | Local engineering | feat(voice): open the full lessons by voice |
| 2026-12-26 | `caae622` | Local engineering | docs: describe full lessons by voice |
| 2026-12-26 | `ade2f67` | Local preview | Smooth lesson transitions, refine the reading interface and add read-only curriculum MCP tools |
| 2026-12-26 | `6c6d627` | Local preview | Add voice-accessible Class 6 CBSE practice preview across seven subjects |

## Work without a release verdict

- **Sprint 3F** began from `caae622`. The working tree showed changes to voice timing, confirmation, quiz delivery, saved lessons, microphone recovery and readback. Those edits were still in progress. The earlier review found saved-place loss in 9 of 11 simulated read failures on an older snapshot. Verify the current build before declaring a fix.
- **Interface and tools** at `ade2f67` passed 35 focused browser tests, build, lint and the local MCP client test. The connector exposes syllabus search, lesson retrieval and link checks. The test covered 24 lessons. It did not evaluate a learner’s speech.
- **CBSE preview** at `6c6d627` passed ten focused tests including sign-in, narrow layouts and a scripted spoken journey. The two focused suites overlap. Do not add their totals or treat either run as the full app suite.
- **Content and research** include separate science drafts, navigation challenges, a release audit and a proposed pause-timing study. These are working materials. No participant results, educator approval or deployment is claimed.

## Updating this record

For each milestone record the date, commit, reason for the change, visible learner impact, tests and remaining risks. Link the relevant prompt ID when Claude was involved. Keep an exact build identifier beside each test result. Use the walkthrough in the report notes to prepare the manual and record observed behaviour separately from expected behaviour.

## 27 December 2026 · Engineering update

[22efbad](https://github.com/pranav-0406/Voice2Learn/tree/22efbad2bb760904ffc19b1203aae1cd3e512a41) documents the local voice stack, simplifies interface dependencies and routes curriculum questions through stored summaries and key points. The [manual](../MANUAL.md) covers setup, spoken commands, quiz confirmation and recovery. The microphone investigation is separate. Earlier test totals describe their own revisions.

## 28 December 2026 · Guided quiz and voice handling

These IDs index existing commits on the V2 development branch. The original commit messages and the main branch are unchanged. The earlier manual covers revision 22efbad.

| Change ID | Commit | What changed |
| --- | --- | --- |
| V2L-20261228-C01 | [9668312](https://github.com/pranav-0406/Voice2Learn/commit/9668312) | Codex sprint checkpoint. Subject choice, guest practice, keyboard entry, answer review and recovery after a short disconnect. |
| V2L-20261228-C02 | [eb396b5](https://github.com/pranav-0406/Voice2Learn/commit/eb396b5) | Hold an answer until a separate confirmation and handle corrections. |
| V2L-20261228-C03 | [e83dd44](https://github.com/pranav-0406/Voice2Learn/commit/e83dd44) | Preserve quiz state and unsent text across a dropped connection. |
| V2L-20261228-C04 | [928acbe](https://github.com/pranav-0406/Voice2Learn/commit/928acbe) | Recognise requests for a quiz on the lesson just finished. |
| V2L-20261228-C05 | [6d3848b](https://github.com/pranav-0406/Voice2Learn/commit/6d3848b) | Preserve keyboard focus and clarify captions and listening status. |
| V2L-20261228-C06 | [64eea98](https://github.com/pranav-0406/Voice2Learn/commit/64eea98) | Retry recognition of short subject names. |
| V2L-20261228-C07 | [8c1049c](https://github.com/pranav-0406/Voice2Learn/commit/8c1049c) | Document verification steps and remaining uncertainties. |
| V2L-20261228-C08 | [dda662a](https://github.com/pranav-0406/Voice2Learn/commit/dda662a) | Improve handling of spoken submit and stop requests and add optional test recording. |

[Claude review request V2L-20261228-001](CLAUDE_PROMPTS.md) covers the independent review. The browser checks used disposable learners. They do not measure voice recognition with children or in classrooms.
