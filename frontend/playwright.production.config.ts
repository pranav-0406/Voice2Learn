import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { defineConfig } from '@playwright/test'

/**
 * The built app as it is hosted: one server, one address, pages and API together. Nothing is
 * published. The server listens on this computer only, with a new database and invented learners.
 *
 *   npm run test:production
 */
const PORT = 8012
const URL = `http://127.0.0.1:${PORT}`
// Another name for this computer, as a school would see a hosted site before it has HTTPS.
const HOSTED = 'voice.school.test'

const backendDir = path.resolve(import.meta.dirname, '../backend')
const python = path.join(backendDir, process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python')
const folder = mkdtempSync(path.join(tmpdir(), 'v2l-production-'))
const pages = path.join(folder, 'pages')

process.env.V2L_E2E_API = URL
process.env.V2L_HOSTED_URL = `http://${HOSTED}:${PORT}`

export default defineConfig({
  testDir: './e2e',
  testMatch: '**/*.smoke.ts',
  outputDir: path.join(folder, 'results'),
  timeout: 60_000,
  expect: { timeout: 8_000 },
  workers: 2,
  fullyParallel: true,
  reporter: 'list',
  use: {
    baseURL: URL,
    channel: process.env.V2L_E2E_CHANNEL ?? 'chrome',
    viewport: { width: 1366, height: 768 },
    launchOptions: {
      args: ['--autoplay-policy=no-user-gesture-required', `--host-resolver-rules=MAP ${HOSTED} 127.0.0.1`],
    },
  },
  webServer: {
    command: `npx vite build --logLevel error --outDir "${pages}" --emptyOutDir && cd "${backendDir}" && "${python}" -m uvicorn tests.e2e_app:app --host 127.0.0.1 --port ${PORT}`,
    url: `${URL}/api/health`,
    timeout: 120_000,
    reuseExistingServer: false,
    env: {
      PYTHONDONTWRITEBYTECODE: '1',
      PYTHONUTF8: '1',
      VITE_API_BASE_URL: '',
      VOICE2LEARN_WEB_FOLDER: pages,
      VOICE2LEARN_DATABASE_PATH: path.join(folder, 'smoke.sqlite3'),
      VOICE2LEARN_CLOUD_AI: 'false',
      VOICE2LEARN_STT_PROVIDER: 'local',
    },
  },
})
