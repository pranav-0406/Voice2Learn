# Changes of 28 December 2026, for checking

Written so that Codex, or anyone else, can check each fix. The branch is `claude/project-thread-jwqwur`.

## Start here

- Commit `9668312` holds Codex's own unfinished work from its `v2-sprint` folder, copied unchanged apart from line endings. The later commits build on it. **Do not copy that folder over this branch**, because it would undo the fixes.
- To see only the later changes: `git diff 9668312..claude/project-thread-jwqwur -- v2`
- Use a temporary database and another port, as [TESTING.md](TESTING.md) shows. Never open `v2/data/learners.db`.

## Faults, fixes and tests

Rule tests are in `tests/test_rules.py` and `tests/test_session.py`.

| Fault | Fix | Test |
| --- | --- | --- |
| 1. An answer was marked without being confirmed | `_quiz_turn` holds it, `read_back` reads it, and only a yes in `YES` after that saves it | `test_nothing_is_saved_without_a_read_back_and_then_a_yes`, `conversation.mjs quiz` |
| 2. A correction after marking answered the next question | `graded` and `just_saved` in the tutor. Buttons send their question's id, and an old id is ignored. | `test_a_correction_after_saving_does_not_answer_the_next_question`, `test_a_button_of_a_finished_question_does_nothing` |
| 3. "B, no, I meant A" and "not B" gave B | `settled_choice`, `CORRECTION`, `REFUSED` | `test_the_choice_they_settled_on_is_held_and_read_out` |
| 4. "Actually, option A" used up the second try | Nothing is saved before the yes, so a correction costs nothing | same |
| 5. An old yes could mark an answer | `confirming` is cleared at the start of every turn. A yes spoken over the read-back brings a new one. | `test_no_stale_confirmation`, `test_no_late_confirmation_on_interrupt` |
| 6. "Submit answer" did nothing | It reads the held answer back, or asks for one | `test_nothing_is_saved_without_a_read_back_and_then_a_yes` |
| 7. "C" heard as "see", "wait, A" and "just A" were swallowed | Choices are matched before nods and waiting words | `test_an_answer_said_over_the_tutor_is_not_taken_for_a_nod` |
| 8. "Open quiz" skipped the subject | `_pick_subject` asks, and understands "I want science please" | `test_a_subject_can_be_named_in_a_sentence` |
| 9. "I'm not Asha" chose Asha | Refused names are left out in `_who` | `test_a_name_that_is_refused_is_not_chosen` |
| 10. A stopped model lost the saved answer | The answer is taken back only after the model has replied | `test_a_stopped_model_does_not_lose_the_saved_answer` |
| 11. Words typed offline vanished | They stay in the box, and the status says Connecting | `dropped.mjs` |
| 12. Reconnecting lost the quiz | A one-use token brings back the question, tries and held answer, but never a pending yes | `dropped.mjs`, `screens.mjs` |
| 13. Silent until the microphone question was answered | The connection opens first | `waiting.mjs` |
| 14. Focus was lost on every line | Buttons are rebuilt only when their content changes | `waiting.mjs` |
| 15. Nothing announced, and choice shown only by colour | A filled marker and `aria-pressed`. "You said" and the status are announced only while the microphone is off, because a screen reader's voice could be heard as an answer. | `waiting.mjs` |
| 16. Wrong status after a cough or an unfinished sentence | The server sends the status again | `test_a_cough_does_not_hide_that_a_reply_is_being_made` |
| 17. "Answer faster" kept the learned pause | The learned pauses are cleared | `test_answering_faster_forgets_the_long_pauses` |
| 18. Shortcuts started the lesson | Only the focused Start button does | `waiting.mjs` |
| 19. The connection warning talked over the tutor | It is spoken only after 4 seconds offline, and stops on return | by reading `connect` in `web/app.js`, no test |
| 20. Large text on a narrow screen | Fits at 320 pixels, and every button can be reached | `waiting.mjs` |

Found while testing:

- "Give me the quiz" after a lesson asked for a subject.
- "B, Solid." was not shown when the tutor said it a second time.
- Every choice was crossed out once a question was marked.
- The page's own hint contained "submit answer" and "open quiz", so a learner who said them at that moment was taken for an echo.
- The microphone icon was blocked by the page's own security rule.

## Not proven

- **No real voice has been tried.** Every spoken test uses synthetic voices in silence. Children, accents, laptop speakers and noise are untested.
- A screen reader has not been run. Only the attributes it reads were checked.
- After a connection loss the held quiz can be recovered for 90 seconds. A restart of the app loses it.
- Nobody is told when a child says something worrying. That decision is still open.

## Suggested order

1. Run the rules: `.venv\Scripts\python -m pytest`
2. Start a test server, then run `dropped.mjs`, `waiting.mjs`, `conversation.mjs <folder> quiz`.
3. Read `_quiz_turn` and `hear` in `server/tutor.py`, and `_finish_turn` in `server/session.py`. A wrong save could only come from there.
4. Try to save an answer without a read-back and a separate yes. If you can, that is a fault.
