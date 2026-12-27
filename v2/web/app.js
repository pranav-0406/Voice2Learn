import { createDiagram } from './diagrams.js'
import { createMatter } from './matter.js'

const $ = id => document.getElementById(id)
const matter = createMatter($('matter')), diagram = createDiagram($('diagram'))
const LETTERS = ['A', 'B', 'C']

let socket, sound, gain, meter, microphone, ear, retry = 0
let muted = false, started = false, thinking = false, hearing = false, learnerId = null
let waiting = null          // a line whose sound has not arrived yet
let queue = [], playing = null, finished = true
let useBrowserVoice = false
let mapWanted = false       // opened with the button, so it stays until it is closed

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
    matter.listen(Math.min(1, sum / (data.length / 8) / 32768 * 14))
    if (socket?.readyState === WebSocket.OPEN) socket.send(data.buffer)
  }
  ear.createMediaStreamSource(microphone).connect(node)
  microphone.getAudioTracks()[0].onended = () => { problem('The microphone was disconnected. Plug it in and turn it on again.', true); setMuted(true, true) }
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
  $('talk').hidden = $('bar').hidden = $('settings').hidden = false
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
    problem('The connection to the tutor was lost. Trying again.', retry === 0)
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
    closeMap()
    clearProblem()
  } else if (message.type === 'thinking') thinking = message.on
  else if (message.type === 'hearing') hearing = message.on
  else if (message.type === 'duck') gain.gain.setTargetAtTime(.18, sound.currentTime, .04)
  else if (message.type === 'unduck') { thinking = false; gain.gain.setTargetAtTime(1, sound.currentTime, .1) }
  else if (message.type === 'stop') stopSound()
  else if (message.type === 'settings') useSettings(message)
  else if (message.type === 'end') { finished = true; thinking = false; playNext() }
  else if (message.type === 'no_voice') useBrowserVoice = true
  else if (message.type === 'problem') { thinking = false; problem(message.text); if (message.audio) waiting = message }
  else if (message.type === 'scroll') scrollPage(message.to)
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
  if (line.type === 'line') show(line)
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

function show(line) {
  if (line.scene) { scene = line.scene; if ($('map').hidden) drawScene() } else diagram.next()
  if (line.cheer) matter.splash()
  showView(line.view, line.scene)
  showCaption(line)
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
    matter.voice(peak)
    requestAnimationFrame(look)
  }
  look()
}

// ---- the screen ----

let scene = 'mixed'
function drawScene() { matter.show(scene); diagram.show(scene) }

// Every lesson is a small tank. It fills up as the learner gets to know the lesson.
let mapShown = ''
function showMap(subjects) {
  const opening = $('map').hidden
  if (!opening && mapShown === JSON.stringify(subjects)) return
  mapShown = JSON.stringify(subjects)
  const tank = lesson => {
    const item = document.createElement('li'), button = document.createElement('button'), name = document.createElement('span'), level = document.createElement('small')
    const known = lesson.known === null ? 0 : Math.max(1, Math.round(lesson.known * 10))
    button.type = 'button'
    button.style.setProperty('--full', known / 10)
    button.toggleAttribute('data-here', lesson.here)
    name.textContent = lesson.title
    level.textContent = lesson.known === null ? '' : `${known} in 10`
    button.setAttribute('aria-label', `${lesson.title}, ${lesson.draft ? 'draft, ' : ''}${lesson.known === null ? 'not started' : `known about ${known} in 10`}`)
    button.append(name, level)
    button.onclick = () => { closeMap(); send({ type: 'open', lesson: lesson.id }) }
    item.append(button)
    return item
  }
  const group = (subject, heading, lessons) => {
    const column = document.createElement('section'), title = document.createElement('h2'), list = document.createElement('ul')
    column.dataset.colour = subject.subject
    title.textContent = heading[0].toUpperCase() + heading.slice(1)
    list.append(...lessons.map(tank))
    column.append(title, list)
    return column
  }
  const checked = subjects.map(subject => [subject, subject.lessons.filter(lesson => !lesson.draft)]).filter(([, lessons]) => lessons.length)
  const drafts = subjects.map(subject => [subject, subject.lessons.filter(lesson => lesson.draft)]).filter(([, lessons]) => lessons.length)
  $('map').replaceChildren(
    ...checked.map(([subject, lessons]) => group(subject, subject.subject, lessons)),
    ...drafts.map(([subject, lessons]) => { const row = group(subject, `${subject.subject} drafts, not checked by a teacher yet`, lessons); row.className = 'drafts'; return row }))
  $('map').hidden = false
  document.body.classList.add('mapping')
  $('topics').setAttribute('aria-expanded', 'true')
  $('topics').textContent = 'Close'
  $('topics').setAttribute('aria-label', 'Close topics')
  if (opening) { matter.show('draw:none'); diagram.show('draw:none') }
}
function hideMap() {
  if ($('map').hidden) return
  $('map').hidden = true
  document.body.classList.remove('mapping')
  $('topics').setAttribute('aria-expanded', 'false')
  $('topics').textContent = 'Topics'
  $('topics').removeAttribute('aria-label')
  $('caption').hidden = false
  drawScene()
  for (let i = 0; i < 8; i++) diagram.next() // it was complete, or nearly, when the topics opened
}
function closeMap() { mapWanted = false; hideMap() }

function useSettings(chosen) {
  document.documentElement.toggleAttribute('data-large', chosen.text === 'large')
  document.documentElement.toggleAttribute('data-calm', chosen.motion === 'calm')
  matter.calm(chosen.motion === 'calm')
  for (const name of ['speed', 'voice', 'text', 'motion', 'time']) for (const choice of document.getElementsByName(name)) choice.checked = choice.value === String(chosen[name])
  setTimeout(setWater, 50)
}

function showCaption(line) {
  // A choice being read is marked in the list. The question stays where it is.
  const question = line.view.question
  const read = question?.choices.findIndex(choice => line.text.endsWith(`, ${choice}.`)) ?? -1
  document.querySelectorAll('#choices button').forEach((button, i) => button.toggleAttribute('data-saying', i === read))
  if (read >= 0) return
  $('caption').textContent = line.text.replaceAll("'", '’')
  // The question stays in the large type. What the tutor says about it goes below, once.
  $('caption').toggleAttribute('data-same', line.text === question?.prompt)
  $('caption').hidden = false
  $('caption').toggleAttribute('data-long', line.text.length > 90)
}

function showView(view, scene) {
  if (view.learner_id) learnerId = view.learner_id
  if (view.in_confidence) $('heard').textContent = '' // somebody else may look at this screen
  $('where').textContent = view.learner ? `${view.learner}, ${view.subject}: ${view.lesson}` : ''
  const state = ['solid', 'liquid', 'gas'].includes(scene) ? scene : null
  if (state || scene || view.mode !== 'lesson') setColour(state ?? view.subject)
  const teaching = view.mode === 'lesson' || view.mode === 'teach'
  $('parts').hidden = !teaching
  $('parts').replaceChildren(...(teaching ? view.parts : []).map((name, i) => {
    const item = document.createElement('li')
    item.textContent = name
    if (view.mode === 'lesson' && i === view.part) item.setAttribute('aria-current', 'step')
    if (view.told?.includes(i)) item.dataset.told = ''
    return item
  }))
  $('topics').hidden = !view.learner
  if (view.map) showMap(view.map)
  else if (!mapWanted) hideMap()
  const question = view.question
  document.body.classList.toggle('asking', Boolean(question))
  $('count').textContent = question ? `Question ${question.number} of ${question.of}` : ''
  $('question').hidden = !question
  $('question').textContent = question?.prompt.replaceAll("'", '’') ?? ''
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

// The page and the water take the colour of the subject, or of the state of matter.
function setColour(name) {
  document.body.dataset.colour = name
  const style = getComputedStyle(document.body)
  matter.colours(style.getPropertyValue('--page').trim(), style.getPropertyValue('--deep').trim())
}
const setWater = () => matter.water($('bar').hidden ? 0 : $('bar').getBoundingClientRect().top + 18)
new ResizeObserver(setWater).observe($('bar'))
addEventListener('resize', setWater)
addEventListener('scroll', setWater, { passive: true })
new ResizeObserver(setWater).observe($('talk')) // longer words push the water down on a small screen

function problem(text, aloud = false) {
  $('problem').textContent = text
  $('problem').hidden = false
  // The tutor's own voice comes from the server, so without it the browser speaks.
  if (aloud && started && window.speechSynthesis) speechSynthesis.speak(new SpeechSynthesisUtterance(text))
}
function scrollPage(to) {
  const top = to === 'top' ? 0 : to === 'bottom' ? document.body.scrollHeight : scrollY + (to === 'up' ? -.7 : .7) * innerHeight
  scrollTo({ top, behavior: document.documentElement.hasAttribute('data-calm') || matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' })
}
function clearProblem(start = '') { if ($('problem').textContent.startsWith(start)) $('problem').hidden = true }

async function setMuted(off, forced = false) {
  if (!off && !microphone?.active) {
    try { await openMicrophone(); clearProblem() } catch { return problem('The microphone is still blocked or missing. Allow it from the icon beside the address, then try again.') }
  }
  muted = off
  hearing = false
  if (off) {
    matter.listen(0)
    // Release the microphone, so that the browser and Windows both show it as off.
    if (!forced) { microphone?.getTracks().forEach(track => track.stop()); ear?.close() }
    send({ type: 'mic_off' })
  }
  $('mute').textContent = off ? 'Turn microphone on' : 'Turn microphone off'
  $('mute').setAttribute('aria-pressed', String(off))
  showState()
}

setColour(document.body.dataset.colour)
diagram.show('mixed')
$('start').onclick = () => start()
addEventListener('keydown', event => {
  if (!started && !$('start').disabled && !['Tab', 'Shift', 'Control', 'Alt', 'Meta'].includes(event.key) && document.activeElement?.tagName !== 'A') { event.preventDefault(); start() }
})
$('topics').onclick = async () => {
  if (!$('map').hidden) return closeMap()
  try { showMap(await (await fetch(`/api/map?learner=${learnerId}`)).json()); mapWanted = true; $('caption').hidden = true } catch { problem('The topics could not be loaded. Check that the app is still running.') }
}
$('settings').onclick = () => $('settings-box').showModal()
$('settings-box').addEventListener('change', ({ target }) => send({ type: 'setting', name: target.name, value: target.name === 'speed' ? Number(target.value) : target.value }))
addEventListener('keydown', event => { if (event.key === 'Escape' && mapWanted && !$('settings-box').open) closeMap() })
$('mute').onclick = () => setMuted(!muted)
$('typing').onsubmit = event => {
  event.preventDefault()
  const text = $('typed').value.trim()
  if (text) { send({ type: 'text', text }); $('typed').value = '' }
}
checkReady()
