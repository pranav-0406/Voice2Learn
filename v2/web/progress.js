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
  const measured = report.subjects.filter(subject => subject.answers >= report.enough)
  if (!measured.length) return `There are not enough answers yet to say what ${name} is strong or weak in. A quiz or two in each subject will show it.`
  const missing = report.subjects.filter(subject => subject.answers < report.enough).map(subject => subject.name)
  return `No weak subject so far in ${measured.map(subject => subject.name).join(', ')}.${missing.length ? ` There are not enough answers yet in ${missing.join(', ')}.` : ''}`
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
  $('mistakes').replaceChildren(...report.mistakes.map(item => make('tr', make('td', item.question), make('td', item.said), make('td', item.answer))))
  $('teach-section').hidden = !report.teach_backs.length
  $('teach').replaceChildren(...report.teach_backs.map(item => make('tr', make('td', item.lesson), make('td', item.result))))
  $('people').hidden = document.querySelectorAll('#people button').length < 2 // nobody to choose between
  $('remove').hidden = !report.may_delete
  $('report').hidden = false
}

const send = (method, body) => ({ method, headers: { 'Content-Type': 'application/json' }, body: body && JSON.stringify(body) })
let people = [], confirmed = null

async function load() {
  try {
    const { names, me, may_make_lessons, may_manage } = await get('/api/me')
    const locked = names.length > 0 && !me
    $('maker').hidden = !may_make_lessons
    $('sign-out').hidden = $('own-section').hidden = !me
    $('lock').hidden = !locked
    $('logins-section').hidden = !may_manage
    $('report').hidden = $('people').hidden = true
    $('title').textContent = 'Progress'
    if (locked) {
      $('who').replaceChildren(...names.map(name => new Option(name, name)))
      $('summary').textContent = 'This page is for parents and teachers. Sign in to see it.'
      return $('pin').focus()
    }
    people = await get('/api/learners')
    if (may_manage) showLogins(names.length ? await get('/api/logins') : [])
    $('people').replaceChildren(...people.map(person => {
      const button = make('button', person.name)
      button.type = 'button'
      button.dataset.id = person.id
      button.onclick = () => show(person.id).catch(failed)
      return button
    }))
    if (people.length) return await show(people[0].id)
    current = null
    $('summary').textContent = me && !me.in_charge
      ? `No children are chosen for you yet, ${me.name}. Ask the person in charge of the logins to choose them.`
      : 'Nobody has started yet. After someone talks to the tutor and answers some questions, their progress appears here.'
  } catch { failed() }
}

function failed() { $('report').hidden = true; $('summary').textContent = 'Progress could not be loaded. Check that the app is still running, then reload this page.' }

function ask(title, text, action) {
  $('confirm-title').textContent = title
  $('confirm-text').textContent = text
  confirmed = action
  $('confirm').showModal()
}

// Whom each parent and teacher can see. A tick is saved at once.
function showLogins(logins) {
  $('logins-text').textContent = logins.length
    ? 'A parent sees only the children ticked for them. A teacher sees only their class, and can make lessons. Children need no password: they tell the tutor their name.'
    : 'Anyone who uses this computer can open this page. Make a login if children should not see it. The first person to do so is in charge, sees everyone and adds the others.'
  $('new-login-title').textContent = logins.length ? 'Add another login' : 'Make the first login'
  $('logins').replaceChildren(...logins.map(login => {
    const box = make('fieldset', make('legend', `${login.name}, ${login.role}${login.in_charge ? ', in charge' : ''}`))
    if (login.in_charge) box.append(make('p', 'Sees every learner.'))
    else if (!people.length) box.append(make('p', 'Nobody has talked to the tutor yet, so there is no one to choose.'))
    else box.append(...people.map(person => {
      const tick = make('input'), label = make('label', tick, person.name)
      tick.type = 'checkbox'
      tick.checked = login.learners.includes(person.id)
      tick.onchange = async () => {
        const learners = [...box.querySelectorAll('input')].flatMap((other, i) => other.checked ? [people[i].id] : [])
        try { await get(`/api/logins/${login.id}`, send('PUT', { learners })); $('logins-note').textContent = `Saved. ${login.name} ${tick.checked ? 'can now see' : 'can no longer see'} ${person.name}.` } catch (error) { tick.checked = !tick.checked; $('logins-note').textContent = error.message }
      }
      return label
    }))
    const remove = make('button', 'Remove login')
    remove.type = 'button'
    remove.className = 'plain'
    remove.setAttribute('aria-label', `Remove the login of ${login.name}`)
    remove.onclick = () => ask(`Remove the login of ${login.name}?`, logins.length === 1 ? 'This page will be open to everyone who uses this computer. No answers are erased.' : 'They will not be able to sign in. No answers are erased.', async () => {
      try { await get(`/api/logins/${login.id}`, { method: 'DELETE' }); await load(); $('logins-note').textContent = 'The login is removed.' } catch (error) { $('logins-note').textContent = error.message }
    })
    box.append(remove)
    return box
  }))
}

$('lock').onsubmit = async event => {
  event.preventDefault()
  const pin = $('pin').value
  $('pin').value = ''
  try { await get('/api/sign-in', send('POST', { name: $('who').value, pin })); load() } catch (error) { $('summary').textContent = error.message; $('pin').focus() }
}
$('sign-out').onclick = async () => { await get('/api/sign-out', { method: 'POST' }).catch(() => {}); location.reload() }
$('new-login').onsubmit = async event => {
  event.preventDefault()
  const name = $('new-name').value
  try {
    await get('/api/logins', send('POST', { name, role: $('new-role').value, pin: $('new-login-pin').value }))
    $('new-login').reset()
    await load()
    $('logins-note').textContent = `${name} can now sign in.`
  } catch (error) { $('logins-note').textContent = error.message }
}
$('own-pin').onsubmit = async event => {
  event.preventDefault()
  try { await get('/api/me/pin', send('POST', { present: $('present-pin').value, pin: $('next-pin').value })); $('own-note').textContent = 'Your new PIN is saved.' } catch (error) { $('own-note').textContent = error.message }
  $('own-pin').reset()
}
$('print').onclick = () => print()
$('remove').onclick = () => { const { id, name } = current; ask(`Delete ${name}?`, 'Their name and all their answers will be erased. This cannot be undone.', async () => {
  try { await get(`/api/learners/${id}`, { method: 'DELETE' }) } catch { return failed() }
  load()
}) }
$('keep').onclick = () => $('confirm').close()
$('delete').onclick = () => { $('confirm').close(); confirmed?.() }
load()
