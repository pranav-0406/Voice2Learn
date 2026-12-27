# Voice2Learn project history through Sprint 3F

**26 December 2026 · Sprint 3F in progress**

Voice2Learn aims to reduce the hand movements needed for a Class 6 learner to study independently. The strongest result so far is a simulated offline session covering lesson access, narration, a quiz, progress and sign-out after assisted or manual sign-in. Real-world independence and learning outcomes remain open questions.

[Current user manual](../MANUAL.md) · [Current technology choices](../TECHNOLOGY_DECISIONS.md)

**Historical scope.** The local branch history (`git log --branches`) places `main` at `100b78d` and the checked-out hands-free branch at `caae622`. The separate local branch `feat/3f-interface-tools` adds `ade2f67` followed by `6c6d627`. These notes distinguish committed features from working changes and proposals. Results below come from the cited project reports. No tests were rerun for these notes.

## How the design evolved

| Stage | Engineering decision and effect |
| --- | --- |
| 16–23 October · inception through Sprint 2 | The initial structure and API contract (`f746e44`–`f103140`) led to a FastAPI health check, learning API and transcription (`77ecee8`, `a62b6ae`). Integration and speech controls (`f94215f`, `82f8451`, `100b78d`) connected React, browser narration and SQLite learner records. Allowed commands handled navigation. Lesson questions used keyword retrieval over stored curriculum with optional AI assistance. |
| Sprint 2.5 · stabilisation | A partial transcript could trigger an action as speech resumed. The listener began checking for renewed sound and adapting its wait after pauses. The team also corrected handling of refusals and removed routine transcript logging. In 88 synthetic steps per version, wrong actions fell from four to zero and unnecessary repeats from ten to six. |
| Sprints 3A–3C · navigation and reliable grading | Offline routing distinguished similar subject names and respected refusals. Phone layouts kept feedback visible and submission controls reachable (`e11f4c9`, `9040431`). After a lost reply, the app retrieved the saved result. A second tab showed the original answer instead of taking credit for it (`faf76da`). Tests deliberately dropped replies after the server saved an answer. |
| Sprint 3D · choice and control | B was correct on 35 of 77 questions. Per-learner option ordering reduced this positional bias while preserving grading. Screen-aware commands added scrolling and reading controls. A lesson question during confirmation could leave the prompt visible but inactive. The fix preserved the pending choice (`4a7136a`–`61ec988`, including `5c53096`). |
| Sprint 3E · offline session | A shared listener starts at sign-in, suspends capture during narration and releases the microphone at sign-out. The interpreter considers corrections, refusals and screen context before acting. Ambiguity prompts clarification. After setup, one local server serves the built interface and API (`949c94b`–`d6208a0`). |
| Full lessons · follow-up | Only seven chapter links were valid, six pointed to missing lessons and eleven were empty. Both routing layers also blocked full lessons. Validating catalogue IDs, resolving old links and allowing lesson routes made all 24 Tamil Nadu lessons reachable by voice. Resume selects the more recent summary or full lesson, down to the lesson level (`dacf5fa`, `caae622`). |

Sources include the October evaluation (local `docs/EVALUATION_REPORT.md`), Sprint 2.5 review (local `docs/SPRINT_2_5_REVIEW.md`) and sprint reports 3A (local `docs/SPRINT_3A.md`), 3B (local `docs/SPRINT_3B.md`), 3C (local `docs/SPRINT_3C.md`) and 3D (local `docs/SPRINT_3D.md`).

## What the evidence establishes

- **Verified locally in the reported runs.** The full-lesson report (local `docs/FULL_LESSONS_BY_VOICE.md`) records 981 backend passes, including chapter lookup by name and number on two database configurations, and five built-app checks. The browser run had 414 passes, one failure and four skips. The failed test passed after its outdated chapter limit was corrected. A complete green rerun was not reported.
- **Scripted language.** On the Sprint 3E locked set (local `docs/SPRINT_3E.md`) of 224 typed requests, correct clear actions rose from 61/147 to 114/147 (78%). Long or indirect requests rose from 2/37 to 26/37 (70%). Both missed their respective 90% and 85% goals. Wrong actions rose from nine to ten, while harmful actions fell from two to zero on this set. This measures interpretation before the full-lesson changes. It cannot establish speech accuracy or guarantee safe behaviour.
- **Simulated audio.** With typical recognition timing, 3E handled 227/228 synthetic turns correctly. With instant recognition it cut off 12 turns early. Background noise still triggered listening. Scripted browser journeys establish software behaviour under controlled inputs. Real microphones, accents, speech differences, physical phones and assistive technology need separate evaluation.

## Sprint 3F in progress

**Reading interface and curriculum tools · `ade2f67`.** The interface removes entrance animations from lesson cards and key points and revises sign-in, dashboard and reading layouts. An optional read-only MCP connector searches the bundled syllabus, retrieves lessons and checks links without accessing learner records or controlling the app. A link check cannot establish textbook accuracy. The commit includes layout and local protocol checks plus a microphone walkthrough in `docs/MIC_CHECK.md`. Their presence alone establishes no pass result.

**CBSE preview · `6c6d627`.** A separate screen offers one original English-language activity each for Science, Mathematics, English, Social Science, Computational Thinking and AI, Skill Education and Arts. Learners can request hints and compare their reasoning with an explanation. The preview saves no marks or progress. Main navigation and MCP still use the Tamil Nadu catalogue. The branch's `docs/CBSE_CLASS_6.md` describes the scope. Full alignment, endorsement and deployment remain unverified.

## Manual walkthrough and next work

1. Follow offline setup (local `docs/OFFLINE_READINESS.md`) on the intended build. Use a disposable profile and fresh test database. Check local transcription and an installed English voice. Disconnect, keep the tab visible, type credentials privately, select **Sign in and start voice** and allow microphone access. Reloading or hiding the tab can require a manual restart.
2. Say “Full lesson science chapter two”, then “Read lesson”. Try “Pause” and “Continue” between sentences. Start a quiz, say “Option B”, then “No, option C”. Check that C remains unsaved. Say “Submit answer” and “Yes … no, wait” in one turn. Stop if it submits. Otherwise confirm deliberately and check for one result.
3. Check “Show my progress”, “Continue my lesson” and confirmed logout. Verify the microphone releases. On the preview branch, also try “Open CBSE”, “Open AI”, “Hint”, “Reveal answer” and “Read explanation” from a signed-in session. Record delays, retries, cut-offs and physical interventions without retaining audio or credentials.

**Before release**, reconcile local changes with the 3F branch and repeat the complete checks on one identified build. Recheck earlier saved-place failures (local `docs/release-readiness/progress-04/REPORT.md`) during interrupted lookups and verify that opening a lesson never implies completion. Test offline setup on a clean device, use fresh unseen wording and assess real speech with consent. A self-test cannot establish accessibility for learners.

**Before expanding CBSE**, have teachers verify editions, pages and learning outcomes. Separate content, quizzes, bookmarks and progress by board, grade, edition and medium. Check switching boards and profiles, including failed lookups, before enabling graded work.
