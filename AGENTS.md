# Voice2Learn project instructions

## Claude correspondence

Pranav wants every prompt that Codex gives Claude about Voice2Learn documented for the project report and manual. This applies to new threads, project coordinator messages, follow-ups, short corrections, retries, status requests and delegated sends.

1. Before sending, open `docs/project-history/CLAUDE_PROMPTS.md`. Use the documentation worktree on `docs/project-history` as the canonical copy. Locate it with `git worktree list`. If unavailable, use a local copy and reconcile by ID before publishing. Never switch the active engineering checkout to log a message.
2. Append a separate entry for each message using the register template and a unique ID. Record the intended text verbatim, recipient, date and time in India, purpose and relevant attachments. Mark private omissions explicitly. Never store credentials, PINs, learner details, recordings, personal machine paths or private chat dumps.
3. Update delivery after sending. Preserve sent wording. Append outcome, supporting commit or test evidence, limitations and next steps when available. Keep unverified requests distinct from completed work. If delivery fails, retain the failed entry.
4. Keep documentation changes separate from app changes. Publish only reviewed, authorized documentation. Never push application commits as part of a documentation update.
