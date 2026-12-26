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
