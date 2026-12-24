# Speech interaction: decisions and measurements

> Sections 2 and 4 to 6 describe Sprint 2 and are kept as measured. Sprint 2.5 results are in `SPRINT_2_5_REVIEW.md` and `benchmarks/sprint-2-5/`.

Sprint 2, 23 December 2026. Every voice here is a synthetic Windows voice (David or Zira, adult, American English) and every noise is generated. **These results do not show that the app works for people who stutter, for children, or in a classroom.** Section 5 lists what would.

## 1. How the app decides you have finished

The old rule was one number: after 950 ms of silence, stop recording. Silence alone cannot tell "option B" from "option …", so any single number is wrong for someone.

`frontend/src/voice/endpoint.ts` uses the words as well:

1. After 950 ms of silence, transcribe the audio so far **while the microphone stays open** (a preview).
2. Look at the words. "Option B" is complete. "Option", "the answer is" and "option B, sorry" stop part-way.
3. Complete: accept. Part-way: wait for up to 4 s of silence, then ask "Which option?". Anything else: 1.6 s.
4. If the learner speaks again before that, drop the preview and transcribe the whole utterance.

Local Whisper needs about 3 s for a preview. That time used to be spent with the microphone off. Keeping it on is why a learner can pause for longer without everyone else waiting for longer.

**The cost:** anything said nearby during those seconds joins the utterance. The result is usually "I could not match that", which costs a repeat and changes nothing.

## 2. Before and after

Fifteen spoken cases, two synthetic voices, three versions of the app, run in turn on the same computer with real browser capture and local Whisper `small` on the CPU. The old versions used the old server. "Correct" means the right option was selected at the end, or nothing for a refusal.

| Case | Old, 950 ms | Old, 2,000 ms | Adaptive |
|---|---|---|---|
| "Option B" | 2/2 | 2/2 | 2/2 |
| "Option C" | 2/2 | 2/2 | 2/2 |
| Full sentence | 2/2 | 2/2 | 2/2 |
| "Option … B", 0.7 s pause | 2/2 | 2/2 | 2/2 |
| 1.0 s pause | 0/2 | 2/2 | 2/2 |
| 1.5 s pause | 0/2 | 2/2 | 2/2 |
| 2.0 s pause | 0/2 | 0/2 | 2/2 |
| 3.0 s pause | 0/2 | 0/2 | 2/2 |
| "The answer is … option B" | 0/2 | 2/2 | 2/2 |
| Repeated sound | 2/2 | 2/2 | 2/2 |
| Repeated word with a pause | 0/2 | 2/2 | 2/2 |
| Correction without a pause | 2/2 | 2/2 | 2/2 |
| Correction after a pause | 0/2 | 2/2 | 2/2 |
| Refusal, nothing should be selected | 2/2 | 2/2 | 2/2 |
| Second voice after the answer | 2/2 | 0/2 | 0/2 |
| **Total** | **16/30** | **24/30** | **28/30** |
| **Wrong option left selected** | **2** | **0** | **0** |
| **Median time, complete commands** | 3.8 s | 4.9 s | 3.9 s |

Time runs from the end of speech to the selection appearing, and covers the six complete commands per version.

- **The gain:** pauses up to 3 s now work, and complete commands take about as long as before. Waiting 2 s for everyone fixes shorter pauses and adds about a second to every command.
- **The loss:** when a second voice speaks 1.3 s after the answer, the old version had already closed the microphone. The two patient versions hear both and ask again. No wrong option was selected.
- **The two wrong selections:** the old version kept "option B" and lost the correction that followed a pause.
- **Not a general success rate:** there are only two voices, and the cases were chosen to include known failures. One person wrote both the cases and the code.
- **One test error:** the adaptive 2.0 s case for David recorded a correct result and then exceeded the test's 90 s limit. A rerun of that case passed for both voices (5.2 s and 4.8 s). The table keeps the original rows. The whole run took 1.1 hours instead of the expected 25 minutes, and the cause was not established.
- **One later change:** the measured build had a 25 s final safety stop, now 60 s. No case came near either limit.

## 3. Personal pace, without the cloud

*Changed in Sprint 2.5. The Sprint 2 rule and why it was wrong are in `SPRINT_2_5_REVIEW.md`.*

After each sentence the app understood, it stores one number: the longest pause inside it, or 0 if there was none. It keeps the last 10, per learner, in that browser. The second longest, plus 25%, becomes the wait. "Give me more time to finish speaking" in the microphone settings sets a longer wait at once.

- It can only add time to the defaults, and stops at 3 s for complete speech and 8 s for part-finished speech.
- One slow sentence changes nothing. Two do.
- Fluent sentences push old pauses out, so the wait gets shorter again after at most nine of them.
- Unfinished commands, failed recognition, time limits and background sound teach nothing.
- Learning never changes the "more time" choice. "Forget My Pauses" clears only the learned numbers.
- No audio, words or voice characteristics are kept.

The rules are unit-tested. Whether they suit a real learner is unknown. 10 sentences, second longest, 25%, 4 s and 8 s are starting values chosen by reasoning, not fitted to data.

## 4. Technologies considered

| Technology | Decision | Reason |
|---|---|---|
| Silero VAD in the browser | **Next candidate, after a microphone test** | Clearly better with steady noise, no better with other voices (table below) |
| Silero VAD on the server | Already in use | faster-whisper ships and runs it (`VOICE2LEARN_STT_VAD_FILTER`) |
| DeepFilterNet | No | It targets a problem not seen here, and may make recognition worse |
| Personalised endpointing | **Built**, as pause lengths only | Section 3 |
| Speaker verification | No | Needs a voiceprint of each child, and is least reliable for short phrases |
| Interruptible narration | Not yet | Needs an echo test with real speakers. "Stop Speech" works by touch and keyboard |

### Silero VAD compared with the current loudness detector

Twelve clips per row. "End noticed" means 950 ms of quiet was detected within 300 ms of the true end. "False speech" means the noise alone counted as speech.

| Room | End noticed: loudness | End noticed: Silero | False speech: loudness | False speech: Silero |
|---|---|---|---|---|
| Quiet | 12/12 | 12/12 | 0/12 | 0/12 |
| Fan, 20 dB below the speaker | 12/12 | 12/12 | 0/12 | 0/12 |
| Fan, 10 dB below | **0/12** | 12/12 | 12/12 | 0/12 |
| Fan, 5 dB below | 0/12 | 12/12 | 12/12 | 0/12 |
| Fan, as loud as the speaker | 0/12 | 12/12 | 12/12 | 0/12 |
| Other voices, 20 dB below | 12/12 | 10/12 | 0/12 | 12/12 |
| Other voices, 10 dB below | 0/12 | 4/12 | 12/12 | 12/12 |
| Other voices, as loud | 0/12 | 0/12 | 12/12 | 12/12 |

- **What this shows:** the loudness detector never hears the end of speech beside a strong fan. The app then falls back to a preview after 6.5 s of continuous sound, so commands still work but slowly. The old version waited 6.5 s too.
- **Why not add it now:** this test skips the browser's own noise suppression, which the app turns on and which may already remove a fan. Test that first. In the browser, Silero needs [ONNX Runtime Web's WebAssembly files and a model served with the app](https://github.com/ricky0123/vad), to keep it working offline.
- **What it cannot do:** it detects speech, not *your* speech. Chatter still counts.

### DeepFilterNet

[DeepFilterNet](https://arxiv.org/abs/2305.08227) is efficient (its authors report a real-time factor of 0.19 on one notebook CPU thread) and is designed to make speech sound better to people. In Sprint 1, Whisper already recognised 22/22 commands with fan noise as loud as the speaker. A [2025 study](https://arxiv.org/abs/2512.17562) of a different enhancer, MetricGAN+, found that it made recognition worse in all 40 tested combinations, including with Whisper. DeepFilterNet itself was not tested here.

### Speaker verification

It could reject a bystander, but it means enrolling and storing a biometric of each child. Research on [children's voices changing over one to three years](https://arxiv.org/abs/2502.10511) and on [short utterances](https://doi.org/10.1007/s00034-023-02535-8) treats both as open problems, and "yes" is as short as speech gets. Confirming before submitting reduces the harm without identifying anyone. It does not stop a bystander who also says "yes".

### Interruptible narration

The microphone is off while the app speaks, so it does not hear itself. Listening during speech needs echo cancellation that covers browser speech. A [WebRTC issue](https://github.com/webrtc/samples/issues/1243) reports that Chrome cancelled only WebRTC call audio. [Chrome also offers system echo cancellation](https://developer.chrome.com/blog/more-native-echo-cancellation) on some platforms. Neither can be judged with a synthetic microphone. The first experiment is: play narration through laptop speakers, record with the microphone open, and count how often the detector fires.

## 5. What would count as evidence

- **Stuttering:** consented recordings or sessions with people who stutter, reporting cut-offs and task completion per person. Inserted pauses are not stuttering: they contain no blocks, prolongations or tension.
- **Classrooms:** recordings in real rooms, with real distances and other children speaking.
- **Children and Indian English:** consented speech from the intended learners.
- Work with children needs institutional approval, guardian consent and minimal data collection.

## 6. Repeat the measurements

`frontend/e2e/benchmark/manifest.json` was written before the new code. Do not edit a case to improve a result.

```powershell
node e2e/make-speech.mjs "$env:TEMP\v2l-speech"
```

```powershell
..\backend\.venv\Scripts\python.exe e2e\benchmark\vad_compare.py "$env:TEMP\v2l-speech"
```

The comparison of versions runs one case at a time: 60 cases took 15 minutes, and this run of 90 took 1.1 hours. `frontend/playwright.bench.config.ts` explains the settings. Raw results: `docs/benchmarks/endpointing-2026-12-23.jsonl`.
