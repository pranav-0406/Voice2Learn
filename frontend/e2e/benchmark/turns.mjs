// Runs the turn-timing measurement in `turns.ts` and prints a table. See the comment there.
import { execFileSync } from 'node:child_process'
import { existsSync, writeFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import process from 'node:process'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { createServer } from 'vite'

const here = dirname(fileURLToPath(import.meta.url))
const root = resolve(here, '../..')
const option = name => {
  const at = process.argv.indexOf(`--${name}`)
  return at === -1 ? null : process.argv[at + 1]
}

const venv = join(root, '../backend/.venv')
const python = [join(venv, 'Scripts/python.exe'), join(venv, 'bin/python')].find(existsSync)
if (!python) throw new Error('backend/.venv is missing. See the README for how to set it up.')

const vite = await createServer({ root, configFile: false, logLevel: 'error', server: { middlewareMode: true, hmr: false, watch: null }, optimizeDeps: { noDiscovery: true } })
try {
  const bench = await vite.ssrLoadModule('/e2e/benchmark/turns.ts')
  const texts = bench.everyText()
  const server = JSON.parse(execFileSync(python, [join(here, 'turn_states.py')], { input: JSON.stringify(texts), env: { ...process.env, PYTHONUTF8: '1', PYTHONDONTWRITEBYTECODE: '1' } }))
  if (option('states')) writeFileSync(option('states'), JSON.stringify(server, null, 1) + '\n')
  const old = option('before') ? await vite.ssrLoadModule(pathToFileURL(resolve(option('before'), 'endpoint.ts')).href.replace('file:///', '/@fs/')) : null
  const { rows, table } = await bench.measure(server, old, option('explore') !== null)
  console.log(table)
  if (option('out')) writeFileSync(option('out'), rows.map(row => JSON.stringify(row)).join('\n') + '\n')
} finally {
  await vite.close()
}
