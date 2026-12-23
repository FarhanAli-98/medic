import { mkdirSync } from 'node:fs'
import { readFile } from 'node:fs/promises'
import { createServer, type ServerResponse } from 'node:http'
import type { AddressInfo } from 'node:net'
import { dirname } from 'node:path'
import { fileURLToPath } from 'node:url'
import { GivingStore } from './giving.ts'

const staticFiles: Record<string, [string, string]> = {
  '/': ['index.html', 'text/html; charset=utf-8'],
  '/styles.css': ['styles.css', 'text/css; charset=utf-8'],
  '/dashboard.js': ['dashboard.js', 'text/javascript; charset=utf-8'],
}

const securityHeaders: Record<string, string> = {
  'X-Content-Type-Options': 'nosniff',
  'Content-Security-Policy': "default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
  'X-Frame-Options': 'DENY',
  'Referrer-Policy': 'same-origin',
  'Permissions-Policy': 'camera=(), microphone=(), geolocation=()',
  'Cross-Origin-Opener-Policy': 'same-origin',
}

function json(response: ServerResponse, status: number, payload: unknown): void {
  response.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' })
  response.end(JSON.stringify(payload))
}

export function createApp(store: GivingStore, { production = process.env.APP_ENV === 'production' } = {}) {
  const headers = production
    ? { ...securityHeaders, 'Strict-Transport-Security': 'max-age=31536000; includeSubDomains' }
    : securityHeaders
  const actions: Record<string, (url: URL) => void> = {
    '/api/run': () => store.run(),
    '/api/advance': () => { store.advanceDay(); store.run() },
    '/api/reset': () => store.reset(),
    '/api/replace-method': url => {
      store.replaceExpiredMethod(url.searchParams.get('gift') ?? '')
      store.run()
    },
  }

  return createServer(async (request, response) => {
    for (const [name, value] of Object.entries(headers)) response.setHeader(name, value)
    try {
      const url = new URL(request.url ?? '/', 'http://127.0.0.1')
      const path = url.pathname
      if (request.method === 'GET' && path === '/healthz') {
        json(response, 200, { status: 'ok' })
        return
      }
      if (request.method === 'GET' && path === '/api/state') {
        json(response, 200, store.snapshot())
        return
      }
      if (request.method === 'POST' && Object.hasOwn(actions, path)) {
        if (request.headers['x-giving-demo'] !== '1') {
          json(response, 403, { error: 'Use the local dashboard or send the X-Giving-Demo header.' })
          return
        }
        actions[path](url)
        json(response, 200, store.snapshot())
        return
      }
      if (request.method === 'GET' && Object.hasOwn(staticFiles, path)) {
        const [file, type] = staticFiles[path]
        const contents = await readFile(new URL(`./public/${file}`, import.meta.url))
        response.writeHead(200, { 'Content-Type': type })
        response.end(contents)
        return
      }
      json(response, 404, { error: 'Page or endpoint not found.' })
    } catch (error) {
      console.error(error)
      if (!response.headersSent) json(response, 500, { error: 'The demo could not finish this operation.' })
      else response.destroy()
    }
  })
}

if (import.meta.main) {
  const path = process.env.GIVING_DB || fileURLToPath(new URL('./giving.sqlite', import.meta.url))
  const host = process.env.GIVING_HOST || '127.0.0.1'
  const port = Number(process.env.GIVING_PORT || 4317)
  mkdirSync(dirname(path), { recursive: true })
  const store = new GivingStore(path)
  const server = createApp(store)
  const run = setInterval(() => {
    try {
      store.run()
    } catch (error) {
      console.error('Scheduled processing failed. The worker will try again.', error)
    }
  }, 30_000)

  server.listen(port, host, () => {
    const { port: listening } = server.address() as AddressInfo
    console.log(`Giving Ops is running at http://${host}:${listening}`)
  })

  function shutdown(): void {
    clearInterval(run)
    server.close(() => store.close())
    // Requests finish in milliseconds. Drop any connection still open after five seconds.
    setTimeout(() => server.closeAllConnections(), 5_000).unref()
  }
  process.once('SIGINT', shutdown)
  process.once('SIGTERM', shutdown)
}
