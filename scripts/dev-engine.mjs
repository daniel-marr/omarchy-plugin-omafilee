#!/usr/bin/env node
// Development: sets up an engine archive you built yourself (engine/build.sh), running the plugin's own set-up steps
// with the download replaced by a copy. The archive must be the one engine.lock.json names: same size, same SHA-256.
//
//   node scripts/dev-engine.mjs <archive>
import { spawnSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { homedir } from 'node:os'
import { load } from '../tests/load.mjs'

const Install = load('EngineInstall.js', ['archOf', 'parseLock', 'paths', 'steps', 'verify'])
const archive = process.argv[2]
if (!archive) {
  console.error('usage: node scripts/dev-engine.mjs <archive>')
  process.exit(2)
}

const machine = spawnSync('uname', ['-m'], { encoding: 'utf8' }).stdout
const lock = Install.parseLock(readFileSync(new URL('../engine.lock.json', import.meta.url), 'utf8'), Install.archOf(machine))
if (!lock.ok) {
  console.error(`engine.lock.json: ${lock.error}`)
  process.exit(1)
}
const paths = Install.paths(process.env.XDG_DATA_HOME || `${homedir()}/.local/share`, lock)

for (const step of Install.steps(lock, paths)) {
  const argv = step.name === 'download' ? ['cp', '--', archive, paths.archive] : [...step.argv]
  const run = spawnSync(argv[0], argv.slice(1), { encoding: 'utf8', maxBuffer: 64 * 1024 * 1024 })
  const why = run.status !== 0 ? run.stderr.trim() || `exit ${run.status}` : Install.verify(step, lock, run.stdout)
  if (why) {
    console.error(`${step.name}: ${why}`)
    spawnSync('rm', ['-rf', '--', paths.staging, paths.archive])
    process.exit(1)
  }
  console.log(`${step.name} ok`)
}
console.log(`Engine ready at ${paths.engine}`)
