import { createDots } from './dots.js'

const $ = id => document.getElementById(id)
const dots = createDots($('dots'))
const LETTERS = ['A', 'B', 'C']
const level = $('level')
for (let i = 0; i < 18; i++) level.append(document.createElement('i'))

let socket, sound, gain, meter, microphone, ear, retry = 0
let muted = false, started = false, thinking = false, hearing = false, learnerId = null
let waiting = null          // a line whose sound has not arrived yet
let queue = [], playing = null, finished = true
let useBrowserVoice = false

// ---- before the conversation ----

const NAMES = { understanding: 'understanding', hearing: 'listening', voice: 'the voice' }
const FIXES = {
  understanding: 'The language model is not answering. Start Ollama, then restart this app.',
  hearing: 'The speech recognition model is missing. Run setup.cmd to add it. You can still type.',
  voice: 'The natural voice is missing, so the browser will read aloud instead. Run setup.cmd to add it.',
}
async function checkReady() {
  let ready
  try { ready = await (await fetch('/api/ready')).json() } catch { $('opening-note').textContent = 'The app has stopped. Start it again, then reload this page.'; return setTimeout(checkReady, 3000) }
  const starting = Object.keys(ready).filter(name => ready[name] === 'starting')
  const missing = Object.keys(ready).filter(name => ready[name] === 'missing')
  if (starting.length) {
    $('opening-note').textContent = `Loading ${starting.map(name => NAMES[name]).join(' and ')}. The first time can take a minute.`
    return setTimeout(checkReady, 700)
  }
  $('opening-note').textContent = missing.map(name => FIXES[name]).join(' ') || 'Press any key to start, and allow the microphone if the browser asks.'
  $('start').disabled = false
  $('start').textContent = 'Start talking'
  $('start').focus()
  if (missing.length) return // leave the message up until someone has read it
  // Once the microphone has been allowed, the learner does not need to touch anything.
  try {
    const allowed = await navigator.permissions.query({ name: 'microphone' })
    if (allowed.state === 'granted') start(true)
  } catch { /* some browsers cannot tell */ }
}

async function openMicrophone() {
  microphone = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } })
  ear = new AudioContext({ sampleRate: 16000 })
  await ear.audioWorklet.addModule('ear.js')
  const node = new AudioWorkletNode(ear, 'ear')
  node.port.onmessage = ({ data }) => {
    if (muted) return
    let sum = 0
    for (let i = 0; i < data.length; i += 8) sum += Math.abs(data[i])
    showLevel(sum / (data.length / 8) / 32768)
    if (socket?.readyState === WebSocket.OPEN) socket.send(data.buffer)
  }
  ear.createMediaStreamSource(microphone).connect(node)
  microphone.getAudioTracks()[0].onended = () => { problem('The microphone was disconnected. Plug it in and turn it on again.'); setMuted(true, true) }
}

async function start(byItself = false) {
  if (started) return
  started = true
  sound = new AudioContext()
  gain = sound.createGain()
  meter = sound.createAnalyser()
  meter.fftSize = 256
  gain.connect(meter).connect(sound.destination)
  if (byItself && sound.state !== 'running') {
    await Promise.race([sound.resume(), new Promise(done => setTimeout(done, 400))])
    if (sound.state !== 'running') { sound.close(); started = false; return }
  }
  sound.resume()
  $('opening').hidden = true
  $('talk').hidden = $('bar').hidden = false
  $('caption').textContent = 'Hello!'
  try { await openMicrophone() } catch (error) {
    setMuted(true, true)
    problem(error.name === 'NotAllowedError' ? 'The microphone is blocked. Allow it from the icon beside the address, then turn it on below. You can also type.' : 'No microphone was found. Connect one and turn it on below, or type.')
  }
  connect()
  watchVoice()
}

// ---- the connection ----

function connect() {
  socket = new WebSocket(`ws://${location.host}/talk${learnerId ? `?learner=${learnerId}` : ''}`)
  socket.binaryType = 'arraybuffer'
  socket.onopen = () => { retry = 0; clearProblem('The connection') }
  socket.onmessage = ({ data }) => typeof data === 'string' ? receive(JSON.parse(data)) : receiveSound(data)
  socket.onclose = () => {
    stopSound()
    thinking = hearing = false
    showState()
    problem('The connection to the tutor was lost. Trying again.')
    setTimeout(connect, Math.min(8000, 500 * 2 ** retry++))
  }
}
const send = message => socket?.readyState === WebSocket.OPEN && socket.send(JSON.stringify(message))

function receive(message) {
  if (message.type === 'line') {
    thinking = finished = false
    if (message.audio) waiting = message
    else { queue.push(message); playNext() }
  } else if (message.type === 'heard') {
    $('heard').textContent = `You said: ${message.text}`
    clearProblem()
  } else if (message.type === 'thinking') thinking = message.on
  else if (message.type === 'hearing') hearing = message.on
  else if (message.type === 'duck') gain.gain.setTargetAtTime(.18, sound.currentTime, .04)
  else if (message.type === 'unduck') { thinking = false; gain.gain.setTargetAtTime(1, sound.currentTime, .1) }
  else if (message.type === 'stop') stopSound()
  else if (message.type === 'end') { finished = true; thinking = false; playNext() }
  else if (message.type === 'no_voice') useBrowserVoice = true
  else if (message.type === 'problem') { thinking = false; problem(message.text) }
  else if (message.type === 'view' && !playing && !queue.length) showView(message)
  showState()
}

function receiveSound(data) {
  if (!waiting) return
  const line = waiting, samples = new Int16Array(data)
  waiting = null
  line.buffer = sound.createBuffer(1, samples.length, line.rate)
  const channel = line.buffer.getChannelData(0)
  for (let i = 0; i < samples.length; i++) channel[i] = samples[i] / 32768
  queue.push(line)
  playNext()
}

// ---- speaking ----

function playNext() {
  if (playing) return
  const line = queue.shift()
  if (!line) {
    if (finished && !waiting) send({ type: 'quiet' })
    return showState()
  }
  playing = line
  send({ type: 'playing', id: line.id })
  if (line.scene) dots.show(line.scene)
  showView(line.view, line.scene)
  showCaption(line)
  showState()
  const done = () => { if (playing === line) { playing = null; line.source = null; setTimeout(playNext, 140) } }
  if (line.buffer) {
    line.source = sound.createBufferSource()
    line.source.buffer = line.buffer
    line.source.connect(gain)
    line.source.onended = done
    line.source.start()
  } else if (useBrowserVoice && window.speechSynthesis) {
    const words = new SpeechSynthesisUtterance(line.text)
    words.lang = 'en-IN'
    words.onend = words.onerror = done
    speechSynthesis.speak(words)
  } else line.timer = setTimeout(done, 900 + line.text.length * 55)
}

function stopSound() {
  const line = playing
  queue = []; playing = waiting = null; finished = true
  if (line?.source) { line.source.onended = null; line.source.stop() }
  clearTimeout(line?.timer)
  window.speechSynthesis?.cancel()
  if (gain) { gain.gain.cancelScheduledValues(sound.currentTime); gain.gain.setValueAtTime(1, sound.currentTime) }
}

function watchVoice() {
  const wave = new Uint8Array(meter.fftSize)
  const look = () => {
    let peak = 0
    if (playing) { meter.getByteTimeDomainData(wave); for (const value of wave) peak = Math.max(peak, Math.abs(value - 128) / 128) }
    dots.voice(peak)
    requestAnimationFrame(look)
  }
  look()
}

// ---- the screen ----

function showCaption(line) {
  // A choice being read is marked in the list. The question stays where it is.
  const question = line.view.question
  const read = question?.choices.findIndex(choice => line.text.endsWith(`, ${choice}.`)) ?? -1
  document.querySelectorAll('#choices button').forEach((button, i) => button.toggleAttribute('data-saying', i === read))
  if (read >= 0) return
  $('caption').textContent = line.text
  // Keep the question in sight while a hint or a reply is in the large type.
  if (question && line.text !== question.prompt) $('count').textContent += `. ${question.prompt}`
  $('caption').toggleAttribute('data-long', line.text.length > 90)
}

function showView(view, scene) {
  if (view.learner_id) learnerId = view.learner_id
  $('where').textContent = view.learner ? `${view.learner}, ${view.subject}: ${view.lesson}` : ''
  const state = ['solid', 'liquid', 'gas'].includes(scene) ? scene : null
  if (state || scene || view.mode !== 'lesson') document.body.dataset.colour = state ?? view.subject
  const teaching = view.mode === 'lesson' || view.mode === 'teach'
  $('parts').hidden = !teaching
  $('parts').replaceChildren(...(teaching ? view.parts : []).map((name, i) => {
    const item = document.createElement('li')
    item.textContent = name
    if (view.mode === 'lesson' && i === view.part) item.setAttribute('aria-current', 'step')
    if (view.told?.includes(i)) item.dataset.told = ''
    return item
  }))
  const question = view.question
  document.body.classList.toggle('asking', Boolean(question))
  $('count').textContent = question ? `Question ${question.number} of ${question.of}` : ''
  $('choices').replaceChildren(...(question?.choices ?? []).map((choice, i) => {
    const item = document.createElement('li'), button = document.createElement('button'), letter = document.createElement('b')
    letter.textContent = LETTERS[i]
    button.type = 'button'
    button.disabled = question.tried.includes(i)
    button.toggleAttribute('data-offered', question.pending === i)
    button.append(letter, choice)
    button.onclick = () => send({ type: 'text', text: `option ${LETTERS[i]}` })
    item.append(button)
    return item
  }))
}

function showState() {
  $('state').textContent = muted ? 'Microphone off' : hearing ? 'I can hear you' : thinking ? 'Thinking' : playing ? 'Speaking' : 'Listening'
}

function showLevel(value) {
  const height = Math.min(16, value * 260)
  level.childNodes.forEach((dot, i) => dot.style.setProperty('--y', `${(Math.sin(performance.now() / 90 + i * .8) * height).toFixed(1)}px`))
}

function problem(text) { $('problem').textContent = text; $('problem').hidden = false }
function clearProblem(start = '') { if ($('problem').textContent.startsWith(start)) $('problem').hidden = true }

async function setMuted(off, forced = false) {
  if (!off && !microphone?.active) {
    try { await openMicrophone(); clearProblem() } catch { return problem('The microphone is still blocked or missing. Allow it from the icon beside the address, then try again.') }
  }
  muted = off
  hearing = false
  level.toggleAttribute('data-off', off)
  if (off) {
    showLevel(0)
    // Release the microphone, so that the browser and Windows both show it as off.
    if (!forced) { microphone?.getTracks().forEach(track => track.stop()); ear?.close() }
    // Finish the turn the server may be in the middle of.
    if (socket?.readyState === WebSocket.OPEN) for (let i = 0; i < 24; i++) socket.send(new Int16Array(1024).buffer)
  }
  $('mute').textContent = off ? 'Turn microphone on' : 'Turn microphone off'
  $('mute').setAttribute('aria-pressed', String(off))
  showState()
}

$('start').onclick = () => start()
addEventListener('keydown', event => {
  if (!started && !$('start').disabled && !['Tab', 'Shift', 'Control', 'Alt', 'Meta'].includes(event.key) && document.activeElement?.tagName !== 'A') { event.preventDefault(); start() }
})
$('mute').onclick = () => setMuted(!muted)
$('typing').onsubmit = event => {
  event.preventDefault()
  const text = $('typed').value.trim()
  if (text) { send({ type: 'text', text }); $('typed').value = '' }
}
checkReady()
