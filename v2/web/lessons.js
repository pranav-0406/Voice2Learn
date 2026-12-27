const $ = id => document.getElementById(id)
const make = (tag, props = {}, ...children) => { const element = Object.assign(document.createElement(tag), props); element.append(...children); return element }
let head = '', subject = '', editing = false

async function ask(address, method = 'GET', body) {
  let reply
  try { reply = await fetch(address, { method, headers: body ? { 'Content-Type': 'application/json' } : {}, body: body && JSON.stringify(body) }) } catch { throw new Error('The app is not answering. Check that it is still running.') }
  const answer = await reply.json().catch(() => ({}))
  if (!reply.ok) throw Object.assign(new Error(typeof answer.detail === 'string' ? answer.detail : 'Something in the form is missing or too long.'), { status: reply.status })
  return answer
}
const note = text => { $('note').textContent = text }

function confirm(title, text, action, then) {
  $('confirm-title').textContent = title; $('confirm-text').textContent = text; $('sure').textContent = action
  $('sure').onclick = () => { $('confirm').close(); then() }
  $('confirm').showModal()
}
$('keep').onclick = () => $('confirm').close()

// ---- the lesson format, one field for each line ----

const NAMES = { '+': 'Right answer', '-': 'Wrong answer', '~': 'Hint', '!': 'Why it is right' }
function field(mark, label, value, long = false) {
  const input = make(long ? 'textarea' : 'input', { value, required: true })
  if (!long) input.type = 'text'
  input.dataset.mark = mark
  return make('label', { className: mark === '+' || mark === '-' ? '' : 'wide' }, label, input)
}
function showPieces(text) {
  const pieces = []
  let piece, parts = 0, questions = 0
  for (const line of text.split('\n').map(line => line.trim()).filter(Boolean)) {
    const mark = line[0], rest = line.slice(1).trim()
    if (mark === '#') { head = line; continue }
    if (mark === '=') {
      piece = make('fieldset', { className: 'piece' }, make('legend', { textContent: `Part ${++parts}` }))
      piece.dataset.scene = rest.slice(0, rest.lastIndexOf('|')).trim()
      piece.append(field('=', 'Name', rest.slice(rest.lastIndexOf('|') + 1).trim()))
      pieces.push(piece)
    } else if (mark === '?') piece.append(field('?', 'Question to get them talking', rest))
    else if (mark === 'Q') { piece = make('fieldset', { className: 'piece' }, make('legend', { textContent: `Quiz question ${++questions}` }), field('Q', 'Question', rest)); pieces.push(piece) }
    else if (NAMES[mark]) piece.append(field(mark, NAMES[mark], rest))
    else piece.append(field('', 'What the tutor says', line, true))
  }
  for (const piece of pieces) if (pieces.length > 2) {
    const remove = make('button', { type: 'button', textContent: 'Leave this out', className: 'leave' })
    remove.onclick = () => { piece.remove(); $('check-title').focus() }
    piece.querySelector('legend').after(remove)
  }
  $('pieces').replaceChildren(...pieces)
}
function written() {
  const lines = [head]
  for (const piece of $('pieces').children) for (const input of piece.querySelectorAll('[data-mark]')) {
    const mark = input.dataset.mark
    // A sign at the start of a line has a meaning in the lesson format, so it is not allowed in the text.
    const value = input.value.replace(/\s+/g, ' ').trim()
    lines.push(mark === '=' ? `= ${piece.dataset.scene} | ${value.replaceAll('|', ' ')}` : mark ? `${mark} ${value}` : value.replace(/^[#=?Q+\-~!]+(?=[^a-z])/, '').trim())
  }
  return lines.join('\n') + '\n'
}

function showCheck(text, doubts) {
  showPieces(text)
  $('doubts').replaceChildren(...doubts.map(doubt => make('li', { textContent: doubt })))
  $('doubt-box').hidden = !doubts.length
  $('source').hidden = true; $('check').hidden = false
  $('check-title').focus()
}
function showSource() { $('source').hidden = false; $('check').hidden = true; editing = false }

$('source').onsubmit = async event => {
  event.preventDefault()
  subject = $('subject').value
  $('write').disabled = true
  $('write').textContent = 'Writing the draft'
  note('This can take a minute on a slower computer.')
  try {
    const draft = await ask('/api/lessons/draft', 'POST', { subject, title: $('title').value.trim(), text: $('text').value.trim() })
    note('')
    showCheck(draft.text, draft.doubts)
  } catch (error) { note(error.message) }
  $('write').disabled = false
  $('write').textContent = 'Write a draft'
}

async function save(replace) {
  try {
    const lesson = await ask('/api/lessons', 'POST', { subject, text: written(), replace })
    note(`${lesson.title} is ready. Ask the tutor for it by name, or open Topics.`)
    $('source').reset()
    showSource()
    scrollTo(0, 0)
    list()
  } catch (error) {
    if (error.status === 409) return confirm('Replace the lesson you have?', 'You already added a lesson with this title. The new one will take its place.', 'Replace', () => save(true))
    note(error.message); scrollTo(0, 0)
  }
}
$('check').onsubmit = event => { event.preventDefault(); save(editing) }
$('again').onclick = showSource

async function list() {
  try {
    const lessons = await ask('/api/lessons')
    $('none').hidden = Boolean(lessons.length)
    $('own').replaceChildren(...lessons.map(lesson => {
      const change = make('button', { type: 'button', textContent: 'Change' }), remove = make('button', { type: 'button', textContent: 'Delete' })
      change.setAttribute('aria-label', `Change ${lesson.title}`); remove.setAttribute('aria-label', `Delete ${lesson.title}`)
      change.onclick = async () => { try { const found = await ask(`/api/lessons/${lesson.id}`); subject = found.subject; editing = true; note(''); showCheck(found.text, []) } catch (error) { note(error.message) } }
      remove.onclick = () => confirm(`Delete ${lesson.title}?`, 'The lesson will be erased from this computer. This cannot be undone.', 'Delete', async () => { try { await ask(`/api/lessons/${lesson.id}`, 'DELETE'); list() } catch (error) { note(error.message) } })
      return make('li', {}, make('span', { textContent: `${lesson.title}, ${lesson.subject}` }), change, remove)
    }))
  } catch (error) {
    note(error.message)
    if ([401, 403].includes(error.status)) $('source').hidden = $('own-lessons').hidden = true // nothing here would work
  }
}
list()
