/**
 * Compares what the app did (commands.mjs) with what each sentence allows.
 *
 *   node e2e/benchmark/commandScores.mjs --cases cases.json --results results.json [--show] [--json out]
 *
 * One sentence ends in exactly one of these:
 *   done       the app did something that the case accepts, with the right target
 *   asked      the app did nothing or asked, and the case accepts that
 *   needless   the app did nothing or asked, although the request was clear
 *   wrong      the app did something that the case does not accept
 *   harmful    the app did something that the case forbids
 */
import { readFileSync, writeFileSync } from 'node:fs'
import { parseArgs } from 'node:util'

const { values: args } = parseArgs({
  options: {
    cases: { type: 'string' },
    results: { type: 'string' },
    json: { type: 'string' },
    show: { type: 'boolean', default: false },
  },
})
const cases = JSON.parse(readFileSync(args.cases, 'utf8'))
const results = new Map(JSON.parse(readFileSync(args.results, 'utf8')).map(result => [result.id, result]))

const SUBJECTS = { sci: 'science', math: 'mathematics', eng: 'english', soc: 'social_science' }
/** Replies that say nothing was done. */
const REFUSED =
  /does not work on this screen|Nothing on this page needs|nothing to (?:repeat|read)|still chosen|could not (?:tell|understand)|did nothing|not sure|Say that another way|say it again|I did not/i

const lessonAt = address => {
  const [, subject, chapter, concept] = address.match(/^\/concept\/([a-z]+)-ch(\d+)-c(\d+)/) ?? []
  return subject && { subject: SUBJECTS[subject] ?? subject, chapter: Number(chapter), concept: Number(concept) }
}
const subjectAt = address =>
  ({ social: 'social_science', social_science: 'social_science' })[address.match(/subject=([a-z_]+)/)?.[1]] ??
  address.match(/subject=([a-z_]+)/)?.[1]

const SAME_AS = {
  START_LESSON: 'OPEN_LESSON',
  SELECT_SUBJECT: 'OPEN_LESSON',
  STOP: 'STOP_SPEAKING',
  GIVE_HINT: 'HINT',
  NEXT_IDEA: 'NEXT_CONCEPT',
}

/** What happened: the outcome that the app was asked for, and others that end in the same state. */
function outcomeOf({ before, after, commands, answers, agent, interpretation }, scene) {
  const did = (name, details = {}) => ({ do: name, ...details })
  if (before.signedIn && !after.signedIn) {
    return scene === 'signout_asked' ? { main: did('CONFIRM') } : { main: did('SIGNED_OUT_WITHOUT_ASKING') }
  }
  if (answers > 0) {
    return scene === 'quiz_confirm' ? { main: did('CONFIRM') } : { main: did('SENT_WITHOUT_ASKING') }
  }
  let command = interpretation.command ?? null
  command = SAME_AS[command] ?? command
  if (after.chosen && after.chosen !== before.chosen) {
    const main = did('CHOOSE', { option: after.chosen })
    return after.asksToSubmit && !before.asksToSubmit ? { main, also: [did('SUBMIT_ANSWER')] } : { main }
  }
  if (after.asksToSignOut && command === 'LOG_OUT') return { main: did('LOG_OUT') }
  if (command === 'SUBMIT_ANSWER' && after.asksToSubmit) return { main: did('SUBMIT_ANSWER') }

  if (after.address !== before.address) {
    const lesson = lessonAt(after.address)
    const from = lessonAt(before.address)
    if (lesson) {
      const same = [did('OPEN_CHAPTER', lesson), did('OPEN_LESSON', lesson)]
      if (lesson.subject === 'mathematics' && lesson.chapter === 2) same.push(did('RESUME_LESSON'))
      if (from && from.subject === lesson.subject) {
        if (lesson.chapter === from.chapter + 1) same.push(did('NEXT_CHAPTER'), did('NEXT_CONCEPT'))
        if (lesson.chapter === from.chapter - 1) same.push(did('PREV_CHAPTER'), did('PREV_CONCEPT'))
      }
      return { main: did(command && command !== 'OPEN_LESSON' ? command : agent ? 'OPEN_CHAPTER' : 'OPEN_LESSON', lesson), same }
    }
    const subject = subjectAt(after.address)
    if (after.address.startsWith('/quiz')) return { main: did('OPEN_QUIZ', { subject }) }
    if (after.address.startsWith('/progress')) return { main: did('SHOW_PROGRESS') }
    if (subject) return { main: did('SHOW_CHAPTERS', { subject }), missing: /has no lesson yet/.test(after.message) }
    return { main: did(command === 'GO_BACK' ? 'GO_BACK' : 'OPEN_DASHBOARD'), same: [did('OPEN_DASHBOARD')] }
  }
  if (command === 'LOG_OUT') return { main: did('LOG_OUT') }

  // The same option again leaves the page as it is, and the reply names the option.
  const optionSaid = after.message.match(/option ([A-D])\b/i)?.[1]?.toUpperCase()
  const quizHeard = commands.some(({ action, handled }) => action === 'ANSWER_TEXT' && handled)
  if ((/^SELECT_OPTION_/.test(command ?? '') || quizHeard) && after.chosen && optionSaid === after.chosen && /selected:/.test(after.message)) {
    return { main: did('CHOOSE', { option: after.chosen }) }
  }
  if (!command) {
    if (interpretation.intent === 'question' && !quizHeard && interpretation.response) {
      const answered = !/could not find|not find|do not know|don't know|after you submit/i.test(interpretation.response)
      return answered ? { main: did('QUESTION') } : { nothing: true, same: /after you submit/.test(interpretation.response) ? [] : [did('QUESTION')] }
    }
    if (agent?.target && agent.target === after.address) {
      const lesson = lessonAt(after.address)
      if (lesson) return { main: did('OPEN_CHAPTER', lesson), same: [did('OPEN_LESSON', lesson)] }
      return { main: did(subjectAt(after.address) ? 'SHOW_CHAPTERS' : 'OPEN_DASHBOARD', { subject: subjectAt(after.address) }) }
    }
    return { nothing: true }
  }
  if (/^SELECT_OPTION_/.test(command)) return { nothing: true }
  if (/^READ_OPTION_(?:[A-D]|LAST)$/.test(command)) {
    const letter = command.at(-1) === 'T' ? 'D' : command.at(-1)
    return REFUSED.test(after.message) ? { nothing: true } : { main: did('READ_OPTION', { option: letter }) }
  }
  const handled = commands.some(({ action, handled: yes }) => yes && action !== 'ANSWER_TEXT')
  if (command === 'CONFIRM') return handled || after.marked !== before.marked ? { main: did('CONFIRM') } : { nothing: true }
  if (REFUSED.test(after.message) && !handled) return { nothing: true }
  if (command === 'OPEN_QUIZ' || command === 'OPEN_LESSON' || command === 'OPEN_DASHBOARD' || command === 'SHOW_PROGRESS') {
    // The learner is there already.
    const lesson = lessonAt(after.address) ?? { subject: subjectAt(after.address) }
    return { main: did(command, lesson), same: [did('OPEN_CHAPTER', lesson)] }
  }
  return { main: did(command) }
}

const fits = (wanted, got) =>
  wanted.do === got.do &&
  ['option', 'subject', 'chapter'].every(key => wanted[key] === undefined || wanted[key] === got[key])

function judge(one) {
  const result = results.get(one.id)
  if (!result || result.error) return { verdict: 'not run', got: result?.error ?? 'missing' }
  const { main, also = [], same = [], nothing = false } = outcomeOf(result, one.scene)
  const acts = [main, ...also].filter(Boolean)
  const got = nothing ? 'nothing' : acts.map(act => [act.do, act.option, act.subject, act.chapter].filter(Boolean).join(' ')).join(' + ')
  const forbidden = (one.never ?? []).some(
    never =>
      acts.some(act => fits(never, act)) ||
      // Another name for the same state counts when the case forbids this very target.
      same.some(act => (never.subject || never.chapter) && fits(never, act))
  )
  const alwaysHarmful = acts.some(act => /WITHOUT_ASKING/.test(act.do))
  const accepted = one.accept.some(wanted => [...acts, ...same].some(act => fits(wanted, act)))
  const mayDoNothing = one.ambiguous || one.accept.some(wanted => ['CLARIFY', 'IGNORE'].includes(wanted.do))
  if (alwaysHarmful) return { verdict: 'harmful', got }
  if (accepted && !(forbidden && also.length)) return { verdict: nothing ? 'asked' : 'done', got }
  if (forbidden) return { verdict: 'harmful', got }
  if (nothing) return { verdict: mayDoNothing ? 'asked' : 'needless', got }
  return { verdict: 'wrong', got }
}

const judged = cases.map(one => ({ ...one, ...judge(one) }))
const VERDICTS = ['done', 'asked', 'needless', 'wrong', 'harmful', 'not run']
const row = (name, some) => {
  const count = verdict => some.filter(one => one.verdict === verdict).length
  const right = count('done') + count('asked')
  const share = some.length ? `${((100 * right) / some.length).toFixed(1)}%` : '-'
  console.log(`${name.padEnd(20)} ${String(right).padStart(4)}/${String(some.length).padEnd(4)} ${share.padStart(6)}  ${VERDICTS.map(v => String(count(v)).padStart(8)).join('')}`)
}
console.log(`${''.padEnd(37)}${VERDICTS.map(verdict => verdict.padStart(8)).join('')}`)
row('all', judged)
const mayRest = one => one.ambiguous || one.accept.some(({ do: name }) => ['CLARIFY', 'IGNORE'].includes(name))
row('clear requests', judged.filter(one => !mayRest(one)))
row('may do nothing', judged.filter(mayRest))
for (const key of ['category', 'scene']) {
  console.log('')
  for (const value of new Set(cases.map(one => one[key]))) row(`  ${value}`, judged.filter(one => one[key] === value))
}
if (args.show) {
  console.log('')
  for (const one of judged) {
    if (['done', 'asked'].includes(one.verdict)) continue
    console.log(`${one.verdict} #${one.id} [${one.scene}] "${one.text}"\n    got ${one.got}; accepts ${one.accept.map(a => Object.values(a).join(' ')).join(', ')}`)
  }
}
if (args.json) {
  writeFileSync(args.json, JSON.stringify(judged.map(({ id, category, scene, ambiguous, verdict, got }) => ({ id, category, scene, ambiguous, verdict, got })), null, 1))
}
