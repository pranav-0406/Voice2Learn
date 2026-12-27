const $ = id => document.getElementById(id)
const make = (tag, ...children) => { const element = document.createElement(tag); element.append(...children); return element }
const capital = text => text[0].toUpperCase() + text.slice(1)
let current = null

function tenDots(known) {
  if (known === null) return 'Not known yet'
  const filled = Math.round(known * 10), row = make('span', ...Array.from({ length: 10 }, (_, i) => { const dot = make('i'); if (i < filled) dot.className = 'on'; return dot }))
  row.className = 'ten'
  row.setAttribute('role', 'img')
  row.setAttribute('aria-label', `about ${filled} in 10`)
  return row
}

function row(kind, name, item) {
  const head = make('th', name)
  head.scope = 'row'
  const none = item.answers === 0
  const line = none ? make('tr', head, make('td', 'No answers yet'), make('td', ''), make('td', '')) : make('tr', head, make('td', tenDots(item.known)), make('td', String(item.answers)), make('td', capital(item.level)))
  line.className = none ? `${kind} empty` : kind
  return line
}

function summary(report) {
  const name = report.learner.name
  if (report.weakest) {
    const topic = report.subjects.find(subject => subject.name === report.weakest).topics[0]
    return `${name} needs the most help with ${report.weakest}. A good place to start is ${topic.title}.`
  }
  const measured = report.subjects.filter(subject => subject.measured)
  if (!measured.length) return `There are not enough clear answers yet to say what ${name} is strong or weak in. A quiz or two in each subject will show it.`
  const missing = report.subjects.filter(subject => !subject.measured).map(subject => subject.name)
  return `No weak subject so far in ${measured.map(subject => subject.name).join(', ')}.${missing.length ? ` There are not enough clear answers yet in ${missing.join(', ')}.` : ''}`
}

async function get(address, options) {
  const reply = await fetch(address, options)
  const answer = await reply.json().catch(() => ({}))
  if (!reply.ok) throw Object.assign(new Error(typeof answer.detail === 'string' ? answer.detail : 'Use 4 to 8 digits.'), { status: reply.status })
  return answer
}

async function show(id) {
  const report = await get(`/api/learners/${id}`)
  current = report.learner
  document.querySelectorAll('#people button').forEach(button => button.setAttribute('aria-pressed', String(button.dataset.id === String(id))))
  $('title').textContent = `How ${current.name} is doing`
  $('summary').textContent = summary(report)
  $('due').textContent = report.due ? `${report.due} ${report.due === 1 ? 'question is' : 'questions are'} ready to revise today. The tutor will offer ${report.due === 1 ? 'it' : 'some of them'} at the start.` : report.next_due ? `Nothing to revise today. The next question comes back on ${new Date(`${report.next_due}T12:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'long' })}.` : ''
  $('answers').href = `/api/learners/${id}/answers.csv`
  $('topics').replaceChildren(...report.subjects.flatMap(subject => [row('subject', capital(subject.name), subject), ...subject.topics.map(topic => row('topic', topic.title, topic))]))
  $('mistakes-section').hidden = !report.mistakes.length
  $('mistakes').replaceChildren(...report.mistakes.map(item => make('tr', make('td', item.question), make('td', item.unsure ? `${item.said} (may have been misheard)` : item.said), make('td', item.answer))))
  $('teach-section').hidden = !report.teach_backs.length
  $('teach').replaceChildren(...report.teach_backs.map(item => make('tr', make('td', item.lesson), make('td', item.result))))
  $('people').hidden = document.querySelectorAll('#people button').length < 2 // nobody to choose between
  $('report').hidden = false
}

async function load() {
  try {
    const { has_pin, open } = await get('/api/pin')
    $('lock').hidden = open
    $('people').hidden = $('pin-section').hidden = !open
    if (!open) { $('report').hidden = true; $('title').textContent = 'Progress'; $('summary').textContent = 'This page is for parents and teachers. Type the PIN to open it.'; return $('pin').focus() }
    $('pin-text').textContent = has_pin ? 'This page and the lesson maker need a PIN. They lock again after half an hour without use, or when the app restarts.' : 'Anyone who uses this computer can open this page. Choose a PIN if learners should not see it. They never need it to talk to the tutor.'
    $('no-pin').hidden = !has_pin
    const people = await get('/api/learners')
    $('people').replaceChildren(...people.map(person => {
      const button = make('button', person.name)
      button.type = 'button'
      button.dataset.id = person.id
      button.onclick = () => show(person.id).catch(failed)
      return button
    }))
    if (people.length) return await show(people[0].id)
    current = null
    $('report').hidden = true
    $('title').textContent = 'Progress'
    $('summary').textContent = 'Nobody has started yet. After someone talks to the tutor and answers some questions, their progress appears here.'
  } catch { failed() }
}

function failed() { $('report').hidden = true; $('summary').textContent = 'Progress could not be loaded. Check that the app is still running, then reload this page.' }

const withPin = (method, pin) => ({ method, headers: { 'Content-Type': 'application/json' }, body: pin && JSON.stringify({ pin }) })
$('lock').onsubmit = async event => {
  event.preventDefault()
  try { await get('/api/pin/unlock', withPin('POST', $('pin').value)); $('pin').value = ''; load() } catch (error) { $('pin').value = ''; $('summary').textContent = error.message; $('pin').focus() }
}
$('new-pin-form').onsubmit = async event => {
  event.preventDefault()
  try { await get('/api/pin', withPin('POST', $('new-pin').value)); $('new-pin').value = ''; await load(); $('pin-note').textContent = 'The PIN is saved.' } catch (error) { $('pin-note').textContent = error.message }
}
$('no-pin').onclick = async () => {
  try { await get('/api/pin', withPin('DELETE')); await load(); $('pin-note').textContent = 'The PIN is removed.' } catch (error) { $('pin-note').textContent = error.message }
}
$('print').onclick = () => print()
$('remove').onclick = () => { $('confirm-title').textContent = `Delete ${current.name}?`; $('confirm').showModal() }
$('keep').onclick = () => $('confirm').close()
$('delete').onclick = async () => {
  $('confirm').close()
  try { await get(`/api/learners/${current.id}`, { method: 'DELETE' }) } catch { return failed() }
  load()
}
load()
