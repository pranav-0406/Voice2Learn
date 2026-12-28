# Claude prompt register

This register covers individual Voice2Learn prompts sent by Codex to Claude. Each entry preserves the wording used, the intended outcome and what could be verified. Dates use India time. A prompt is evidence of a request. Use the linked change record and test evidence to establish implementation.

## Historical coverage

The first two entries were recovered from the initiating conversation. Earlier work included hands-free engineering, quiz reliability, offline release checks, science drafts and research. Their complete original prompts were unavailable here. Those topics are summaries only. Claude’s internal delegations and messages sent independently by a person are outside this register.

## V2L-20261226-001 · Start Sprint 3F

- **Date and destination** 26 December 2026 · Claude, Voice2Learn project coordinator
- **Purpose** Route three reviews to engineering and separate performance investigation from production edits.
- **Delivery** Acknowledged. The coordinator reported two working threads, “Make Voice2Learn work hands-free” and “Profile voice delays and jitter”. Quiz and offline verification were deferred until fixes landed.
- **Evidence** The starting engineering commit was `caae622`. The current [change record](CHANGES.md) separates work in progress from committed fixes. No microphone result was reported.

**Exact prompt**

```text
Yes, start Sprint 3F now. Forward all three reviews to Make Voice2Learn work hands-free and start engineering there on High or Extra if available. Engineering alone writes production code and commits only its own changes locally. Reproduce on current HEAD then fix unintended quiz confirmations (including yes…no wait, stale yes, exactly once and honest in-flight feedback), failed bookmark reads and voice retry, filler-only speech, negation and reported commands. Check the flagged freezing item against a reliable source before correcting. Add browser regressions, run isolated offline checks and report skips. Prioritize a stable build for today's manual microphone test. Then measure cold/warm voice and UI timings, reduce delays without cutting off pauses. Start a separate read-only reviewer for performance and jitter profiling now if possible. Have quiz and release reviewers verify after fixes. No push, deployment, account changes, research, real data, microphone use, or unrelated staging. Codex handles separate UI and MCP work outside this checkout. Leave CSS to Codex. Report which threads actually started and any blocks.
```

## V2L-20261226-002 · Integrate the interface and developer tools

- **Date and destination** 26 December 2026 · Claude, Voice2Learn project coordinator
- **Purpose** Integrate one scoped commit at a safe checkpoint.
- **Delivery** Acknowledged by the coordinator on 26 December. Integration was planned after the scoped engineering commits.
- **Evidence** `ade2f67` passed 35 focused browser checks on the isolated branch. The later CBSE commit `6c6d627` was outside this prompt.

**Exact prompt**

```text
Forward to existing Sprint 3F engineering. At the next safe checkpoint after saving your scoped work, review and integrate local commit ade2f67 from feat/3f-interface-tools (UI, developer tools, microphone guide). Preserve unrelated work, never stage .codex or remove the worktree. No push. Build, lint, MCP and 35 focused browser tests passed in isolation. Retest combined app and report readiness for today's microphone test.
```

## V2L-20261226-003 · Publish reviewed feature branches

- **Date and destination** 26 December 2026, 20:12 IST · Claude, Voice2Learn project coordinator
- **Purpose** Give engineering permission to publish verified work with focused commits while preserving main.
- **Delivery** Sent and acknowledged at 20:13 IST.
- **Prompt fidelity** Exact
- **Attachments** None

```text
Pranav now authorizes GitHub feature-branch pushes for reviewed Voice2Learn changes, superseding the earlier no-push direction. Forward this to the existing engineering thread now. Finish the current Sprint 3F fixes, integrate ade2f67 as planned and retest. Review all outgoing commits and diffs for correctness, secrets, private data and unrelated files. Stage only intended files. Keep research, drafts, local settings, diagnostics, AGENTS.md and docs/project-history separate. Use focused commits with clear messages describing actual changes and why, mentioning test scope and limitations where relevant. Push verified engineering work to origin/feat/hands-free-offline-journey. Separately check and push the existing feat/3f-interface-tools branch at 6c6d627 as a CBSE practice preview if verified. Keep that preview separate from the microphone build. Do not push failing or unreviewed work, rewrite history, force-push, merge into main or deploy. Verify each remote SHA against its local commit. Report branch links, commits, checks, skips, withheld changes and any blockers. No need to wait for real microphone testing, but explicitly mark it pending.
```

- **Outcome** On 26 December the coordinator confirmed engineering will publish the two branches independently after review and checks. The CBSE preview stays separate from the microphone build. The server suite reportedly passed 984 tests. Browser fixes were in progress. Both remote commits and real microphone testing await verification.

## V2L-20261226-004 · Prepare the microphone session

- **Date and destination** 26 December 2026, 20:18 IST · Claude, Voice2Learn project coordinator
- **Purpose** Coordinate checks, avoid interference with the test and keep real microphone use under learner control.
- **Delivery** Sent and acknowledged
- **Prompt fidelity** Exact
- **Attachments** None

```text
Pranav will personally test the microphone after dinner. Please coordinate readiness now across the existing Voice2Learn threads. Engineering should finish the combined build checks and authorized reviewed branch pushes, then report the exact stable revision and any blockers. Have quiz reliability and offline release reviewers verify the combined build using disposable fixtures, separate ports and synthetic inputs only. Keep the performance findings available for comparison. Leave science, CBSE and research on standby. Have all threads finish heavy checks before the physical test and stay idle for feedback. No microphone access, recordings, real learner data, deployment, main changes or extra feature work. Codex is preparing an isolated local test on port 18736 from 2bd2be0. Leave that port and instance alone. Tell me if a newer build is needed and give a concise readiness summary with skipped checks.
```

- **Outcome** Coordinator acknowledged and reserved the local test port. It was waiting for the merge. Follow-up 005 supplies the verified revision.

## V2L-20261226-005 · Confirm the combined revision

- **Date and destination** 26 December 2026, 20:20 IST · Claude, Voice2Learn project coordinator
- **Purpose** Correct the coordinator’s stale merge status and start the waiting reviews.
- **Delivery** Sent and acknowledged
- **Prompt fidelity** Exact
- **Attachments** None

```text
The combined commit already exists. I verified local Git HEAD 2bd2be06b69056f29787fb618740c0e62b8bfb93 with parents 1c6e48f and ade2f67. Please start the existing quiz and offline reviewers now on this exact revision, coordinating with engineering so they do not duplicate heavy tests. Use isolated disposable fixtures, no physical microphone or real data. My separate port 18736 already reports offline true, speech loaded and lessons ready. Leave it untouched. Report reviewer status and any test blockers.
```

- **Outcome** Both reviewers confirmed active on 2bd2be0. Engineering owns the full suites. The quiz reviewer is checking confirmations and retries. The offline reviewer is checking bookmarks and startup. No blocker was reported at handoff. Local preflight verified offline mode, lessons, the loaded speech model and five local English voices in Chrome. No physical microphone was used. Final review results are pending.

## V2L-20261227-001 · Resume interrupted verification

- **Date and destination** 27 December 2026, 10:26 IST · Claude, Make Voice2Learn work hands-free
- **Purpose** Finish the full browser run on the published microphone build and check the separate CBSE preview.
- **Delivery** Sent and acknowledged at 10:27 IST
- **Prompt fidelity** Exact
- **Attachments** None

```text
Resume after the lost-folder interruption. Today, 27 December, the goal is a verified offline voice demo. I confirmed origin/feat/hands-free-offline-journey matches 4d1de81 and the CBSE preview is absent remotely. First confirm folder access, check for surviving test workers and recover any completed results. Run the missing full browser regression once on exact 4d1de81 in isolation, report passes, failures, skips, and generated speech separately. Preserve the microphone baseline. Then finish verifying the 6c6d627 CBSE preview separately and push only that reviewed feature branch if it passes the prior publication criteria. Verify the remote SHA or report the exact blocker. Use disposable fixtures and separate ports. Leave port 18736 and the physical microphone alone. No main changes, deployment, real data or speed tuning. Stop your test services when done. Report each milestone and any real demo blocker promptly.
```

- **Outcome** Engineering recovered the interrupted CBSE run with 388 passes and two failures so far, and began verification of 4d1de81. These are partial results.

## V2L-20261227-002 · Recheck jitter findings after the UI merge

- **Date and destination** 27 December 2026, 10:28 IST · Claude coordinator for Profile voice delays and jitter
- **Purpose** Avoid duplicating UI fixes or competing with the microphone session.
- **Delivery** Sent and acknowledged at 10:29 IST
- **Prompt fidelity** Exact
- **Attachments** None

```text
Please route one read-only follow-up to Profile voice delays and jitter only. Engineering is already running the full regression. Compare your earlier jitter findings against the actual merged 4d1de81 source, especially reading.css, main-content alignment, voice status transitions and reserved message space. Identify what was already fixed and the smallest remaining UI change worth testing after Pranav's microphone baseline. Give file references and a measurable before/after test for desktop and phone. Source inspection only. No code changes, test runs, microphone, servers or new threads. Leave the live test on 18736 alone.
```

- **Outcome** The coordinator confirmed the source-only review was sent to the performance thread. Engineering is running the regression independently. Measurements are pending.

## V2L-20261227-003 · Review reported microphone failures

- **Date and destination** 27 December 2026, 10:41 IST · Claude project coordinator
- **Purpose** Trace the four user-reported problems independently while Codex implements changes.
- **Delivery** Sent and acknowledged
- **Prompt fidelity** Exact
- **Attachments** None

```text
Pranav tried the microphone and reported no reply to hello, open quiz skipping subject choice, options not being selected and unsolicited Review States of Matter speech. Codex owns all code edits now. Have the existing quiz and speech reviewer audit commit 4d1de81 read-only immediately. Trace each report separately from recognition through interpretation, client action and speech. Check echo, one-word filtering, quiz defaults, automatic hints and accidental submissions. Give specific files, causes, uncertainty and minimal fixes. Have engineering report the previous regression outcome and stop at a safe checkpoint. No production edits, git writes, pushes, real learner data, microphone or new servers. Return findings in this project.
```

- **Outcome** Claude reviewed revision 4d1de81. The reviewer traced the default Science question to quiz routing and the unsolicited wording to the saved-answer feedback path. The review also identified a stale microphone calibration reading. The triggering action in the original session remains unknown.
- **Evidence and limits** Engineering reported 446 browser passes and four skips on the earlier revision. A later live greeting was missed. The microphone session stopped at the owner's request. No completed physical retest is claimed.
- **Next step** Keep the microphone and quiz revisions separate until a new live check is requested.

## V2L-20261228-001 · Independent V2 sprint reviews

- **Date and destination** 28 December 2026, 10:27 IST · Voice2Learn project coordinator
- **Purpose** Review the quiz safeguards and find sources of interface and speech friction.
- **Delivery** Acknowledged
- **Prompt fidelity** Exact
- **Attachments** None

```text
Start two new read-only Voice2Learn V2 review threads for today’s sprint. Use the Desktop v2 source matching commit 6fd1118. Codex owns edits, commits and publication. First review quiz safety and accessibility. Trace Hello, Open quiz, subject, Option B, correction, submit answer, then a separate yes. Identify concrete ways an answer could be lost or graded accidentally and suggest edge cases. Second review the learning interface and responsiveness, especially wait times, reconnect, keyboard and mobile use. Return a short prioritised list with file references in this project. No changes, tests, servers, microphone, learner data, Git writes or PR actions. Leave PR 1 alone.
```

- **Outcome** 28 December 2026. Claude completed two read-only reviews. The quiz review traced the missing confirmation and subject prompt. The reviewers also identified lost quiz context on reconnect, lost keyboard focus, corrections that could affect a later question and the risk of accepting a stale yes.
- **Evidence** The reviews covered source at 6fd1118. Codex exercised the guided quiz with simulated inputs and isolated desktop and phone-width browser sessions, including a forced reconnect. All 13 sprint files match the snapshot published at 9668312. Later fixes are listed in the [development record](CHANGES.md). No physical microphone check was part of this review.

## V2L-20261228-002 · V2 gaps and performance review

- **Date and destination** 28 December 2026, 18:34 IST · Voice2Learn · Rebuild Voice2Learn from scratch
- **Purpose** Identify remaining barriers to independent study and priorities for interface and performance work.
- **Delivery** Acknowledged
- **Prompt fidelity** Exact
- **Attachments** None

```text
What is still missing from the standalone Voice2Learn V2 app? Review the current v2 code read-only, including the opening page, voice states, quiz and progress. Give Codex your top three remaining gaps for independent learning, specific UI improvements and the most promising latency or jitter fixes. Cite relevant files, distinguish measured results from hypotheses, and flag any work already in progress. Reply here only. No edits, tests, downloads, microphone, recordings, learner data, Git writes or new threads.
```

- **Outcome** 28 December 2026. Claude identified repeated questions inflating the estimate of learning, little practice after a second mistake and no short study plan for the day. It recommended clearer lesson controls and prioritising live speech over the thinking indicator.
- **Evidence** This was a read-only review. The suggestions about competing transcription jobs and gaps in audio playback are hypotheses. Local preview V2L-20261228-C09 passed 387 automated tests, two isolated quiz journeys, simulated voice indicators and an Edge rendering check. In that check the reduced-motion canvas made zero size reads during two idle seconds, down from 110. The review did not measure microphone performance or involve learners.

## Entry format for future prompts

Append one entry per message. Keep the sent wording fixed and add dated outcome notes underneath. Use a distinct ID for a retry and reference the earlier ID. Mark each private omission as `[REDACTED: category]`. A redacted prompt must be labelled redacted.

```markdown
## V2L-YYYYMMDD-NNN · Short title

- **Date and destination** Date and time IST · project and thread
- **Purpose** Sprint, problem, decision or test requested
- **Delivery** Prepared / sent / acknowledged / failed / cancelled
- **Prompt fidelity** Exact / redacted / historical summary
- **Attachments** Safe repository paths or none

> Full message, including follow-up constraints and requested checks.

- **Outcome** Date, response summary, what changed and what remains open
- **Evidence** Commit, test scope, result, skipped checks and any manual step
```
