import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { defineConfig } from '@playwright/test'

// Ports differ from the normal dev ports, so a running demo is never touched.
const API_PORT = 8010
const WEB_PORT = 5183
const API_URL = `http://127.0.0.1:${API_PORT}`
const WEB_URL = `http://127.0.0.1:${WEB_PORT}`

const backendDir = path.resolve(import.meta.dirname, '../backend')
const python = path.join(
  backendDir,
  process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python'
)
// Every run gets a new database. The learner database is never opened.
const databasePath = path.join(mkdtempSync(path.join(tmpdir(), 'v2l-e2e-')), 'e2e.sqlite3')

process.env.V2L_E2E_API = API_URL

export default defineConfig({
  testDir: './e2e',
  outputDir: path.join(tmpdir(), 'v2l-e2e-results'),
  timeout: 60_000,
  expect: { timeout: 8_000 },
  workers: 4,
  fullyParallel: true,
  reporter: 'list',
  use: {
    baseURL: WEB_URL,
    channel: process.env.V2L_E2E_CHANNEL ?? 'chrome',
    viewport: { width: 1366, height: 768 },
    launchOptions: { args: ['--autoplay-policy=no-user-gesture-required'] },
  },
  webServer: [
    {
      command: `"${python}" -m uvicorn tests.e2e_app:app --host 127.0.0.1 --port ${API_PORT}`,
      cwd: backendDir,
      url: `${API_URL}/api/health`,
      reuseExistingServer: false,
      env: {
        PYTHONDONTWRITEBYTECODE: '1',
        PYTHONUTF8: '1',
        VOICE2LEARN_DATABASE_PATH: databasePath,
        VOICE2LEARN_CORS_ORIGINS: WEB_URL,
        // These take precedence over backend/.env. They look like an old cloud setup, with keys
        // that are not real, and none of it may be used while cloud services are not allowed.
        VOICE2LEARN_CLOUD_AI: 'false',
        VOICE2LEARN_STT_PROVIDER: 'groq',
        GROQ_API_KEY: 'fake-key-for-tests',
        VOICE2LEARN_GROQ_API_KEY: 'fake-key-for-tests',
        VOICE2LEARN_OLLAMA_MODEL: 'gpt-oss:120b-cloud',
      },
    },
    {
      command: `npx vite --host 127.0.0.1 --port ${WEB_PORT} --strictPort`,
      url: WEB_URL,
      reuseExistingServer: false,
      env: { VITE_API_BASE_URL: API_URL },
    },
  ],
})
