// Copy the Vite build into backend/app/static without touching gallery/bioicons.
import { cp, rm, mkdir, readdir, copyFile } from 'node:fs/promises'
import { existsSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const root = path.resolve(here, '..')
const dist = path.join(root, 'dist')
const staticDir = path.resolve(root, '..', 'backend', 'app', 'static')

if (!existsSync(dist)) {
  console.error('dist/ not found. Run "npm run build" first.')
  process.exit(1)
}

await mkdir(staticDir, { recursive: true })
await rm(path.join(staticDir, 'assets'), { recursive: true, force: true })
await cp(path.join(dist, 'assets'), path.join(staticDir, 'assets'), { recursive: true })

for (const entry of await readdir(dist, { withFileTypes: true })) {
  if (entry.name === 'assets') continue
  const src = path.join(dist, entry.name)
  const dest = path.join(staticDir, entry.name)
  if (entry.isDirectory()) {
    await rm(dest, { recursive: true, force: true })
    await cp(src, dest, { recursive: true })
  } else {
    await copyFile(src, dest)
  }
}

console.log('Synced frontend build to backend/app/static')
