import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { defineConfig } from '@playwright/test'

/**
 * Compares built copies of the frontend on the same speech, one at a time.
 *   VITE_API_BASE_URL=http://127.0.0.1:8030 npx vite build --outDir <dir>   (this version)
 *   VITE_API_BASE_URL=http://127.0.0.1:8031 npx vite build --outDir <dir>   (an older version)
 *   V2L_SPEECH_DIR=<speech> V2L_BENCH_OUT=<file> V2L_BENCH_ARMS="before:old=<dir>,after=<dir>" \
 *     npx playwright test -c playwright.bench.config.ts
 * V2L_OLD_BACKEND_DIR starts an older backend copy on port 8031 for the older version.
 */
const API_URL = 'http://127.0.0.1:8030'
const backendDir = path.resolve(import.meta.dirname, '../backend')
const python = path.join(
  backendDir,
  process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python'
)
const arms = (process.env.V2L_BENCH_ARMS ?? '').split(',').filter(Boolean).map((entry, index) => {
  const [label, dir] = entry.split('=')
  // "before:old=<dir>" was built for the older backend.
  const [name, old] = label.split(':')
  return { name, dir, api: old ? 'http://127.0.0.1:8031' : API_URL, port: 5190 + index, url: `http://127.0.0.1:${5190 + index}` }
})
process.env.V2L_E2E_API = API_URL
const oldBackendDir = process.env.V2L_OLD_BACKEND_DIR
const backends = [
  { port: 8030, cwd: backendDir },
  ...(oldBackendDir ? [{ port: 8031, cwd: oldBackendDir }] : []),
]
process.env.V2L_BENCH_URLS = JSON.stringify(arms.map(({ name, url, api }) => ({ name, url, api })))

export default defineConfig({
  testDir: './e2e/benchmark',
  testMatch: '*.bench.ts',
  outputDir: path.join(tmpdir(), 'v2l-bench-results'),
  timeout: 90_000,
  // One at a time, because sharing the CPU changes Whisper's latency.
  workers: 1,
  reporter: 'line',
  use: {
    channel: process.env.V2L_E2E_CHANNEL ?? 'chrome',
    viewport: { width: 1366, height: 768 },
    launchOptions: { args: ['--autoplay-policy=no-user-gesture-required'] },
  },
  webServer: [
    ...backends.map(({ port, cwd }) => ({
      command: `"${python}" -m uvicorn app.main:app --host 127.0.0.1 --port ${port}`,
      cwd,
      url: `http://127.0.0.1:${port}/api/health`,
      reuseExistingServer: false,
      env: {
        PYTHONDONTWRITEBYTECODE: '1',
        PYTHONUTF8: '1',
        VOICE2LEARN_DATABASE_PATH: path.join(mkdtempSync(path.join(tmpdir(), 'v2l-bench-')), 'bench.sqlite3'),
        VOICE2LEARN_CORS_ORIGINS: arms.map(arm => arm.url).join(','),
        VOICE2LEARN_STT_PROVIDER: 'local',
        GROQ_API_KEY: '',
        VOICE2LEARN_GROQ_API_KEY: '',
        VOICE2LEARN_OLLAMA_MODEL: '',
        HF_HUB_OFFLINE: '1',
      },
    })),
    ...arms.map(arm => ({
      command: `npx vite preview --outDir "${arm.dir}" --host 127.0.0.1 --port ${arm.port} --strictPort`,
      url: arm.url,
      reuseExistingServer: false,
    })),
  ],
})
