// Creates the synthetic speech used by real-speech.spec.ts and the benchmark, with the voices built into Windows.
// Usage: node e2e/make-speech.mjs <output folder> [manifest]
// Nothing is recorded, downloaded or sent anywhere. Synthetic voices are not evidence about real learners.
import { execFileSync } from 'node:child_process'
import { mkdirSync, readFileSync } from 'node:fs'
import path from 'node:path'

if (!process.argv[2]) throw new Error('Usage: node e2e/make-speech.mjs <output folder> [manifest]')
const outDir = path.resolve(process.argv[2])
mkdirSync(outDir, { recursive: true })

// The second argument picks another benchmark's manifest.
const manifest = JSON.parse(
  readFileSync(process.argv[3] ?? new URL('./benchmark/manifest.json', import.meta.url), 'utf8')
)

// "{700}" is a 700 ms pause.
const lines = {
  'open-quiz': 'open quiz',
  'option-b': 'option B',
  submit: 'submit answer',
  'dont-submit': "don't submit my answer",
  yes: 'yes',
  next: 'next question',
  correction: 'option B {500} sorry, {300} option C',
  repetition: 'o {120} o {120} option {250} b {150} b {150} B',
}
for (const item of manifest.cases) {
  lines[`bench-${item.id}`] = item.say
  if (item.then) lines[`bench-${item.id}-other`] = item.then.otherVoice
}

const toSsml = text =>
  text.replace(/&/g, '&amp;').replace(/'/g, '&apos;').replace(/\{(\d+)\}/g, '<break time="$1ms"/>')

const jobs = manifest.voices.flatMap(voice =>
  Object.entries(lines).map(([name, text]) => ({
    file: path.join(outDir, `${voice}-${name}.wav`),
    ssml:
      `<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="en-US">` +
      `<voice name="Microsoft ${voice} Desktop">${toSsml(text)}</voice></speak>`,
  }))
)

const command = `
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$format = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, 'Sixteen', 'Mono')
foreach ($job in ($env:V2L_SPEECH_JOBS | ConvertFrom-Json)) {
  $synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
  $synth.SetOutputToWaveFile($job.file, $format)
  $synth.SpeakSsml($job.ssml)
  $synth.Dispose()
}`
execFileSync('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', command], {
  env: { ...process.env, V2L_SPEECH_JOBS: JSON.stringify(jobs) },
  stdio: 'inherit',
})
console.log(`Wrote ${jobs.length} files to ${outDir}`)
