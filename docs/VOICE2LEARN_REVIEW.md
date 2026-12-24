# Voice2Learn: independent engineering review and first sprint

> **This describes the app at the end of Sprint 1.** Sprint 2 then fixed pause handling, confirmation before submitting, learner authentication and the two citations. See `HANDOFF.md` for the current state and `docs/SPEECH_EVALUATION.md` for current measurements.

Reviewed on 23 December 2026, on the working folder as it stood: branch `fix/prevent-silent-transcription` at `100b78d`, plus the uncommitted edits already there. Nothing was staged, committed or pushed.

## 1. Summary

**A learner can now complete a quiz by voice, once the microphone has been switched on.** They can open the quiz, hear the question and its options, choose by letter or by saying the answer, correct themselves, submit and move on. This was tested in Chrome with synthetic speech and the local Whisper model. It has not been tested with a physical microphone or a real learner.

**The whole site is not hands-free yet.** Sign-in and switching the microphone on need touch or a keyboard, speech cannot interrupt narration, and a pause of about one second loses the rest of the command.

### The three most important findings

1. **The microphone multiplied itself (fixed).** Each spoken reply started another recording loop. After six commands there were eight live microphone streams, and each utterance was uploaded twice.
2. **Commands acted on the wrong thing (fixed).** "Don't submit my answer" was fuzzy-matched to "submit my answer" (0.84) and permanently recorded an answer. Commands also ran again after a page change, and used the previous page's context.
3. **Learners who pause are cut off (not fixed).** A 700 ms pause inside "option … B" worked. At 1,000 ms or longer the app heard only "option", and the "B" was lost.

**Check before the faculty review:** `docs/RESEARCH_AND_NOVELTY.md` has two unreliable citations. DOI `10.1145/3290605.3300641` belongs to *Will You Accept an Imperfect AI?* (Kocielnik, 2019), not the children's voice survey it is listed under. DOI `10.1016/j.ijhcs.2004.07.003` was not found in Crossref. Replace both, and check the other references by hand.

### Direction

Build one excellent, fully voice-operable Science unit, and make pause handling the research contribution. Postpone vector search, more subjects, Tamil speech, gamification and any UI library migration. None of them removes a barrier that stops a learner today.

## 2. How a spoken command travels

1. `VoiceStatusBar` turns on `useVoice.ts`, which opens the microphone and records with `MediaRecorder`.
2. A loudness detector ends the segment after **950 ms** of silence, or 6.5 s in total.
3. `POST /api/voice/transcribe` runs local Whisper, or Groq if configured. The temporary audio file is then deleted.
4. `POST /api/voice/interpret` tries fixed rules first, then curriculum questions, then an optional LLM.
5. The result becomes a navigation or a `voice-command` event. Unrecognised speech goes to the current quiz question first, otherwise to `POST /api/agent/run`.
6. The microphone is off while the app speaks and for 250 ms afterwards. That prevents echo, and it is also why speech cannot interrupt narration.

`VoiceProvider.tsx`, `AudioCapture.ts` and `VoiceStateMachine.ts` are a second, unused voice path. Their 1,800 ms timeout does not affect learners. Merge or remove them, because they make the code look more patient than it is.

### Data and providers

| Question | Answer |
|---|---|
| What leaves the machine? | Nothing for recognition with `VOICE2LEARN_STT_PROVIDER=local` and blank Groq keys. With Groq, audio, transcripts and page context are sent to it. |
| Is speech output local? | Not guaranteed. `speech.ts` prefers Google or remote browser voices, so spoken text may leave the machine. |
| Is speech logged? | Yes. Transcripts are printed to the backend console and the browser console. |
| What if no model is available? | Transcription returns 503 and an error is shown. Touch and keyboard still work. |
| Is learner data protected? | Not enough. Voice, quiz and progress endpoints accept a learner id without authentication. |
| Is this vector RAG? | No. Retrieval is lexical scoring (minimum score 3.5, minimum term coverage 0.35). There is no FAISS and there are no embeddings. |

`backend/.env` was not read, so your own current provider setting is unconfirmed.

## 3. Feature coverage

Evidence levels: **1** text interpreter, **2** browser with scripted transcripts, **3** browser with synthetic audio and local Whisper, **4** physical microphone or real people. Nothing here has level 4 evidence.

| Feature | Screen / trigger | Handler | Level | Status | Missing test |
|---|---|---|---|---|---|
| Sign in, PIN | Welcome | `/api/learners`, auth routes | none by voice | Touch or keyboard only | Alternative without speaking a PIN |
| Turn microphone on | Voice bar button | `useVoice.ts` | 2 | Needs one gesture; again after "stop listening", reload or permission denial | Automatic resume |
| Open quiz, progress, go back | "open quiz" | `/voice/interpret` | 2 (quiz also 3) | Works, runs once | Physical microphone |
| Open a subject | "open mathematics" | rules | 1 | Works; "open social science" wrongly opens its quiz | Regression test |
| Open a chapter | "take me to science chapter two" | `/agent/run` | 2 | Works with subject and number; "open chapter three" does not | Chapters without concepts |
| Read question and options | "read question" | `QuizView` | 2 | Fixed | Interrupting it |
| Choose an answer | "option B", or the answer text | `quizAnswer.ts` | 3 for letters, 2 for text | Works, including correction and repetition | Real disfluent speech |
| Submit, next | "submit answer", "next question" | `/quiz/answer` | 3 | Works; negation is respected | Spoken confirmation |
| Cancel | "cancel" | `VoiceStatusBar` | 2 | Fixed; microphone stays on | Undo |
| Hint | "hint" | `QuizView` | 2 | Silent, because no hints exist | Content |
| Stop or slow narration | "stop", "slow down" | none | 2 | Not possible by voice | Barge-in |
| Log out, contrast, calibration, vocabulary | dialogs | none | 1–2 | Not possible by voice | All |

## 4. Results

### Automated checks

| Check | Before | After |
|---|---|---|
| Backend tests | 240 passed, 1 skipped | 246 passed, 0 skipped |
| Browser tests, scripted transcripts | 7 of the first 8 journeys failed | 43 passed |
| Browser tests, real local Whisper | none existed | 4 passed (opt-in) |
| Lint, type check, build | pass | pass |
| Main script, gzip | 121.57 kB | 122.99 kB |
| `git diff --check` | not recorded | clean |

The backend suite depends on environment variables: `VOICE2LEARN_STT_PROVIDER=local` makes 13 Groq tests fail, because it outranks the setting those tests patch. Use the command in `HANDOFF.md`.

### Local speech recognition

Whisper `small`, int8, on CPU. Two Windows synthetic voices spoke 11 commands each (n = 22 per row). "Correct" means the right command, or no command for "don't submit my answer".

| Condition | Correct | What happened to the rest |
|---|---|---|
| Clean | 22/22 | |
| Fan-like noise, 10 dB below the speaker | 22/22 | |
| Fan-like noise, as loud as the speaker | 22/22 | |
| Second voice, 10 dB below the speaker | 12/22 | All 10 were rejected, not turned into a wrong command |
| Second voice, as loud as the speaker | 3/22 | All 19 were rejected, not turned into a wrong command |

- **Clean latency:** median 2.77 s, maximum 3.57 s, on top of the 950 ms silence wait. Noise runs shared the CPU, so their timings are not reported. The sample is too small for a useful P95.
- **GPU:** the RTX 5060 is detected, but `cublas64_12.dll` is missing. Nothing was downloaded.
- **Fan noise alone:** produced no text in one 3 s sample.
- **Bystanders:** there is no speaker check, and both synthetic voices were accepted equally. Another person who clearly says "submit answer" would be obeyed.
- **After rejection:** outside a quiz, unrecognised speech still goes to the agent, which may navigate. That step was not measured for the mixed-voice clips.

### Pauses inside "option … B"

Real browser capture and Whisper, two voices per row:

| Pause | Complete command heard |
|---|---|
| 400 ms | 2/2 |
| 700 ms | 2/2 |
| 1,000 ms | 0/2 |
| 1,500 ms | 0/2 |
| 2,000 ms | 0/2 |

Whisper understood the 2,000 ms clips when given the whole file. The endpoint loses the words, not the recogniser.

**Limits:** these are adult synthetic voices in American English with generated noise. They say nothing about children, Indian English, real stuttering or a real classroom.

## 5. What changed in this sprint

| Change | Files |
|---|---|
| One recording segment owns the microphone, with one restart path | `frontend/src/useVoice.ts` |
| Each utterance acts once, with the current page's context; "cancel" keeps listening | `VoiceStatusBar.tsx` |
| Answers by letter or text, self-correction, repetition, spoken options | `quizAnswer.ts` (new), `QuizView.tsx` |
| Visible and announced feedback after each spoken answer | `QuestionCard.tsx`, `styles.css` |
| Negated commands never reach fuzzy matching | `backend/app/voice/interpreter.py` |
| Regression tests, including the previously skipped lesson test | `backend/tests/`, `frontend/e2e/`, `playwright.config.ts` |
| One development dependency, `@playwright/test`, and a `test:e2e` script | `package.json`, `package-lock.json` |

`useVoice.ts`, `VoiceStatusBar.tsx` and `styles.css` already had your edits, and mine sit on top. `App.tsx`, `Navbar.tsx`, `ConceptCard.tsx`, `ConceptViewer.tsx`, `types/index.ts`, `AudioCapture.ts`, `delete_user.py` and `EVALUATION_REPORT.md` are byte-identical to how I found them. The learner database is also unchanged.

### The hardest decision: what to do when unsure

A more forgiving matcher would accept more speech, but the fuzzy stage is what turned "don't submit" into a submission. The new quiz matcher only *selects*, never submits, and returns nothing when the words do not clearly name one option. A misheard answer costs the learner a repeat, never a wrong mark.

To try it, say "option B, sorry, option C", then "not option B". The first selects C. The second changes nothing and says so. The cases are listed in `frontend/e2e/quiz-answer.spec.ts`.

## 6. Ranked issues

| # | Issue | Effect | Suggested fix | Hours |
|---|---|---|---|---|
| 1 | 950 ms endpoint loses words after a pause | Excludes learners who pause or block | Section 7 | 20–25 |
| 2 | Cannot interrupt narration | Learner must wait or touch | Listen for a few stop words during speech, with echo tests | 12–18 |
| 3 | Microphone needs a click after stop, reload or denial | Ends hands-free use | Resume when permission exists; keyboard or switch shortcut | 8–10 |
| 4 | No explanations or hints for any of 77 questions | Wrong answers teach nothing | Section 8 | 20–25 |
| 5 | Submission is final, and bystanders are obeyed | A wrong permanent attempt | Spoken confirmation before submitting | with #1 |
| 6 | Learner endpoints are not authenticated | Progress can be read or changed by id | Require the existing token | 6–8 |
| 7 | Missing voice commands; "social science" misroutes | Dead ends | Add rules and tests | 8–10 |
| 8 | Voice bar covers options on phones; low contrast; dashboard overflow | Hard to read and operate | Section 9 | 8–10 |
| 9 | Transcripts logged; remote voices preferred | Privacy | Remove logs, prefer `localService` voices | 2–3 |
| 10 | Seeds use `INSERT OR IGNORE`, and there are no migrations | Content fixes never reach existing databases | Versioned content import | 6–8 |
| 11 | Calibration presets contradict the live threshold | "Noisy classroom" can have no effect | One threshold rule, tested | 4–6 |

## 7. Research direction

### Questions

1. Does pause handling that depends on the screen and the action reduce cut-offs, compared with a fixed timeout, without adding much delay?
2. Does confirming only irreversible actions reduce wrong submissions with fewer extra turns than confirming everything?
3. How often does a second speaker trigger an action, and does confirmation contain it?

### Candidates

| Candidate | Useful | Different | Feasible | Measurable | Verdict |
|---|---|---|---|---|---|
| Consequence-aware patience and confirmation | High | Medium | High | High | **Pursue** |
| Fine-tuned recognition for stuttered children's speech | High | High | Low: needs consented data | High | Later, with partners |
| Speaker verification | Medium | Low | Medium | High | Avoid: creates voiceprints |
| Vector RAG over the textbook | Low now | Low | High | Medium | Postpone |

### What to build

- **Hold incomplete speech.** If the learner says "option" and stops, keep it and wait for the rest.
- **Match patience to the screen.** Wait longer where a multi-part answer is expected, and act quickly on complete commands.
- **Match caution to consequence.** Reading, selecting and navigating happen at once. Submitting asks "Submit option B?" first.

### What may be claimed

The parts are not new:

- Google patents describe [timeouts adjusted using expected responses](https://patents.google.com/patent/US10339917).
- [Raux's thesis](https://www.lti.cs.cmu.edu/people/alumni/alumni-thesis/raux-antoine-thesis.pdf) models the costs of turn-taking actions.
- [Amazon's work](https://arxiv.org/pdf/2303.13407) adapts endpointing online.
- Confirmation based on the cost of failure is established in [spoken dialogue research](https://www.cs.columbia.edu/~julia/papers/skantz03.pdf).

A defensible claim is: *an open, local implementation that ties patience and confirmation to consequences in a school quiz, with a reproducible evaluation*. My search was limited and found no equivalent for school quizzes. That is not proof that none exists.

### Why it matters

[Lea et al. (2023)](https://arxiv.org/abs/2302.09044) surveyed 61 people who stutter. Of the 59 familiar with voice assistants, 61% gave being cut off as a reason they could not use them more. Tuning the system cut truncation by 79.1%. My reading of the detailed tables, which should be checked in the paper, is that the median delay rose by about 1.2 to 1.7 s. Reducing that trade-off is the opportunity. The survey ages I could find were adult.

Related accessible education work includes [MeowCrophone](https://arxiv.org/pdf/2603.28246), voice control for Scratch, and [Myna](https://myna.cs.ua.edu/), voice-driven block programming. Both focus on programming. Voice2Learn's difference is a curriculum quiz where a recognition error can affect a learner's record.

### Evaluation plan

- **Baselines:** fixed 950 ms, and fixed 2,000 ms.
- **Fixed test set:** write the manifest before tuning and do not change it. Suggested size: 20 commands, 4 voices, 5 pause lengths and 3 noise conditions, or 1,200 clips.
- **Metrics:** hands-free completion, premature cut-offs, bystander false actions, wrong submissions, recovery success, command accuracy, and median and P95 latency. Report the sample size and every failure.
- **Suggested targets:** cut-offs below 5% for pauses up to 2 s, no unconfirmed submissions, and under 300 ms added median delay on complete commands.

Drop the idea if a plain 2,000 ms timeout performs as well.

## 8. Curriculum

| Item | Finding |
|---|---|
| Subjects and chapters | 4 subjects, 24 chapters, Term 1 only |
| Concepts | 15 reach learners; 28 exist in JSON until someone runs `app/tools/ingest_curriculum.py` |
| Depth | About 62 words per concept |
| Questions | 77, each with exactly one keyed answer |
| Explanations, hints, links to a concept | 0 of 77 |
| Correct answer position | A 7, B 35, C 34, D 1; the answer is B or C in 69 of 77 (90%), so always choosing B scores 45% |
| Broken links | 6 chapters point to missing lessons |

I checked structure, not whether every keyed answer is correct. That needs an educator.

**Recommendation:** finish the Science unit on matter first. It should have 4 to 6 concepts of 150 to 250 words, and 20 to 25 questions across three difficulty levels. Each question needs an explanation, a hint, a concept link, a textbook edition and page, and balanced answer positions.

**Validation:** store `draft`, `educator_reviewed` or `retired` with the reviewer and date, and show learners only reviewed questions. Tests can enforce one key, a page reference, an explanation and balanced positions. An LLM may draft text offline, but must never change an answer key.

**Tamil:** do not import the current PDF text directly. On its first 60 pages, `pdftotext` returned Unicode, but 2,935 of 9,186 words (32%) contained misplaced or replacement characters. That is a pattern check, not a reading by a Tamil speaker. OCR should be compared against a hand-typed page before choosing a method. Tesseract is not installed.

## 9. Interface and accessibility

| Quiz before | Quiz after a spoken answer |
|---|---|
| ![Before](review-assets/quiz-before-1366.png) | ![After](review-assets/quiz-after-1366.png) |

The app now shows what it understood beside the button it affects. See also [high contrast](review-assets/quiz-after-high-contrast.png) and [unclear speech at 320 px](review-assets/quiz-unclear-speech-320.png), which was taken before a small final spacing adjustment. All accounts shown are synthetic.

An automated axe audit before the changes, and the screenshots, found these. They remain open:

- **Contrast:** failures on all five signed-in pages, at 3.04 to 4.23 against the required 4.5. The dashboard has 18.
- **Overflow:** the dashboard is 64 px too wide at 390 px and 134 px at 320 px. The voice page is 43 px and 113 px too wide.
- **Voice bar:** it covers quiz options at 390 px and 320 px, visible in the 320 px image.
- **Structure and size:** `.subject-list` has a critical ARIA error, and some dashboard text is below 12 px.
- **High contrast mode:** it changes the navigation and buttons more than the quiz options.

The new quiz note caused no overflow at the three widths. A complete WCAG 2.2 AA audit was not done. Browser zoom, reduced motion, screen readers and a full keyboard pass remain untested.

## 10. Tools

| Tool | Used for | Evidence or reason |
|---|---|---|
| Playwright (project CLI) | Browser journeys, screenshots | `frontend/e2e/` |
| axe-core | Accessibility audit | Section 9; removed afterwards because no saved test uses it |
| Context7 | Playwright configuration docs | `playwright.config.ts` |
| Web search and page reading | Literature, Astryx, skills.sh | Links in this document |
| Crossref | DOI checks | Section 1 |
| context-mode | Reading large outputs | Session only |
| unslop skill | Review of the changed quiz note | Spacing corrected |
| Playwright MCP | Not used | The project CLI gives repeatable tests |
| Chrome DevTools MCP, GitHub MCP | Unavailable | Not seen in this session |
| Claude in Chrome, built-in browser | Not used | Isolated test browser preferred |
| Figma, Supabase, Vercel, Notion, Google apps, Spotify, KiCad | Not used | Unrelated to this work, or would touch your accounts |

**Worth adding later:** [Chrome DevTools MCP](https://github.com/ChromeDevTools/chrome-devtools-mcp) for performance traces. It can see everything in the browser it controls, so use a separate profile with synthetic accounts.

**skills.sh:** nothing was installed.

- `vercel-labs/agent-skills/web-design-guidelines` is a possible future UI checklist. It lists no scripts and passes the site's three security audits.
- `anthropics/skills/webapp-testing` duplicates a skill you already have.
- `microsoft/playwright-cli` shows a failed Snyk audit, so I would not add it without reading it.
- I found no speech-testing skill.

**Meta Astryx:** do not migrate. [Its documentation](https://astryx.atmeta.com/docs/getting-started) requires React 19 and the project uses React 18. It is in beta, adds StyleX, and publishes no bundle size on the pages read. Its setup command also writes agent instruction files. It would not fix the voice problems.

## 11. Roadmap

Estimates are your own engineering hours at 4 to 5 hours a day, five days a week.

| Week | Outcome |
|---|---|
| 1 | Freeze the evaluation set; hold incomplete speech; confirm before submitting |
| 2 | Interrupt narration; resume the microphone; add missing commands |
| 3 | Complete the Science unit with explanations and hints; educator review |
| 4 | Contrast, voice bar and overflow; authentication; remove transcript logs |
| 5 | Evaluation run, physical microphone tests, rehearsal |

- **Strong review build:** about 95 to 120 hours, or 4 to 6 weeks.
- **Validated product:** roughly 300 to 450 further hours over 4 to 6 months. Ethics approval, recruitment and educator time may take longer than the engineering.

**Demo for the next review:** with the network off, open the quiz, hear a question, say "option B, sorry, option C", say "don't submit my answer", then submit. Show the pause table as the problem you are solving next. Disconnecting the network was not tested here, so rehearse it.

## 12. Still needs hardware, people or a second check

**Hardware:** a physical microphone and speakers, echo, real classroom noise, other laptops, and GPU speed.

**People:** Class 6 learners with mobility challenges, people who stutter, Indian English speakers, an educator and a Tamil reader. Work with children needs institutional approval, guardian consent and minimal data collection. No clinical or learning benefit can be claimed yet.

**For Codex to verify independently:**

1. Restore the old `useVoice.ts` in a separate copy that includes the uncommitted edits, and confirm the microphone test fails.
2. Look for speech that `matchQuizChoice` selects wrongly, especially choices containing "no", "not" or numbers.
3. Repeat the pause table with its own audio.
4. Confirm the learner endpoints accept another learner's id, using synthetic accounts.
5. Check every remaining citation in `RESEARCH_AND_NOVELTY.md`.
