// Throwaway PostgreSQL for tests and the demo script: PGlite (Postgres compiled to WASM)
// served over the normal Postgres wire protocol, so psycopg2 can connect to it.
// Usage: node server.mjs   (env: PGLITE_PORT, default 54329; PGLITE_DB, default memory://)
import { PGlite } from '@electric-sql/pglite'
import { PGLiteSocketServer } from '@electric-sql/pglite-socket'

const port = Number(process.env.PGLITE_PORT || 54329)
const db = await PGlite.create({ dataDir: process.env.PGLITE_DB || 'memory://' })  // no extensions, like plain PostgreSQL
const server = new PGLiteSocketServer({ db, port, host: '127.0.0.1', maxConnections: 1 })
await server.start()
console.log(`PGLITE_READY ${port}`)

const stop = async () => {
  try { await server.stop(); await db.close() } finally { process.exit(0) }
}
process.on('SIGINT', stop)
process.on('SIGTERM', stop)
// Exit when the parent process closes our stdin (tests and demo own this server).
process.stdin.on('end', stop)
process.stdin.resume()
