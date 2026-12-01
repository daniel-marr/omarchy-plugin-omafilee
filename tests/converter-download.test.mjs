// Unit tests for EngineInstall.js (fetching and checking the converter), run under Node: node --test tests/
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { load, plain } from './load.mjs'

const Install = load('EngineInstall.js', ['RELEASES', 'archOf', 'parseLock', 'paths', 'steps', 'verify', 'checkListing',
  'describe', 'failure', 'megabytes'])

const sha = 'ab'.repeat(32)
const entry = { url: Install.RELEASES + 'engine-1.0-1/omafilee-engine-1.0-1-linux-x64.tar.zst', size: 1000, sha256: sha }
const lockText = (archives = { x64: entry }, id = '1.0-1') => JSON.stringify({ id, archives })
const lock = Install.parseLock(lockText(), 'x64')
const p = Install.paths('/home/u/.local/share/', lock)

test('archOf names the machine', () => {
  assert.equal(Install.archOf('x86_64\n'), 'x64')
  assert.equal(Install.archOf('aarch64'), 'arm64')
  assert.equal(Install.archOf('riscv64'), '')
})

test('parseLock accepts only a pinned archive from this project', () => {
  assert.equal(lock.ok, true)
  assert.equal(lock.top, 'omafilee-engine-1.0-1')
  const error = (archives, id) => Install.parseLock(lockText(archives, id), 'x64').error
  assert.equal(Install.parseLock('nope', 'x64').error, 'setup.error.lock')
  assert.equal(Install.parseLock(lockText(), 'arm64').error, 'setup.error.processor')
  assert.equal(Install.parseLock(lockText(), '').error, 'setup.error.processor')
  assert.equal(error({ x64: entry }, '../1'), 'setup.error.lock')
  for (const url of ['http://github.com/daniel-marr/omarchy-plugin-omafilee/releases/download/a.tar.zst',
    'https://example.com/a.tar.zst', Install.RELEASES + '../../../evil/a.tar.zst', Install.RELEASES + 'a.tar.zst?x=1',
    'https://github.com/daniel-marr/omarchy-plugin-omafilee.evil.example/releases/download/a'])
    assert.equal(error({ x64: { ...entry, url } }), 'setup.error.lock', url)
  assert.equal(error({ x64: { ...entry, sha256: sha.toUpperCase() } }), 'setup.error.lock')
  assert.equal(error({ x64: { ...entry, size: 0 } }), 'setup.error.lock')
  assert.equal(error({ x64: { ...entry, size: 1.5 } }), 'setup.error.lock')
  assert.equal(error({ x64: { ...entry, size: 400 * 1024 * 1024 } }), 'setup.error.lock')
})

test('the shipped engine.lock.json is valid for every architecture it names', () => {
  const text = readFileSync(new URL('../engine.lock.json', import.meta.url), 'utf8')
  for (const arch of Object.keys(JSON.parse(text).archives))
    assert.equal(Install.parseLock(text, arch).ok, true, arch)
})

test('paths bind the engine folder to the archive', () => {
  assert.equal(p.root, '/home/u/.local/share/omafilee')
  assert.equal(p.engine, '/home/u/.local/share/omafilee/engine-1.0-1-abababababab')
  assert.equal(p.executable, p.engine + '/filee-cli')
  assert.equal(p.catalog, p.engine + '/catalog.json')
})

test('steps check before unpacking and touch only the plugin folder', () => {
  const list = Install.steps(lock, p)
  const names = plain(list).map(s => s.name)
  assert.deepEqual(names, ['prepare', 'clean', 'download', 'size', 'checksum', 'inspect', 'stage', 'unpack', 'discard',
    'activate', 'tidy', 'retire'])
  const download = list.find(s => s.name === 'download').argv
  assert.equal(download[0], 'curl')
  assert.deepEqual(plain(download.slice(-2)), ['--', lock.url])
  assert.equal(download[download.indexOf('--max-filesize') + 1], '1000')
  assert.equal(download[download.indexOf('--proto') + 1], '=https')
  // Every path a step names is inside the plugin's own data folder.
  for (const step of list)
    for (const arg of step.argv.filter(a => a.startsWith('/')))
      assert.ok(arg === p.root || arg.startsWith(p.root + '/'), `${step.name}: ${arg}`)
})

test('verify compares size, checksum and contents', () => {
  const step = check => ({ check })
  assert.equal(Install.verify(step('size'), lock, '1000\n'), '')
  assert.equal(Install.verify(step('size'), lock, '999\n'), 'setup.error.size')
  assert.equal(Install.verify(step('sha256'), lock, sha + '  /x/a.download\n'), '')
  assert.equal(Install.verify(step('sha256'), lock, 'cd'.repeat(32) + '  /x/a.download\n'), 'setup.error.checksum')
  assert.equal(Install.verify(step('sha256'), lock, sha + 'ff  /x\n'), 'setup.error.checksum')
  assert.equal(Install.verify(step('sha256'), lock, ''), 'setup.error.checksum')
  assert.equal(Install.verify({}, lock, 'anything'), '')
})

test('checkListing refuses links, strays and escapes', () => {
  const top = 'omafilee-engine-1.0-1'
  const line = (mode, name) => `${mode} 0/0 123 2026-01-01 00:00 ${name}`
  const ok = [line('drwxr-xr-x', top + '/'), line('-rwxr-xr-x', top + '/filee-cli'), line('-rw-r--r--', top + '/engines/7zip/License file.txt')]
  assert.equal(Install.checkListing(ok.join('\n') + '\n', top), '')
  assert.equal(Install.checkListing('', top), 'setup.error.contents')
  assert.equal(Install.checkListing([...ok, line('lrwxrwxrwx', top + '/x -> /etc/passwd')].join('\n'), top), 'setup.error.contents')
  assert.equal(Install.checkListing([...ok, line('-rw-r--r--', 'elsewhere/x')].join('\n'), top), 'setup.error.contents')
  assert.equal(Install.checkListing([...ok, line('-rw-r--r--', top + '-other/x')].join('\n'), top), 'setup.error.contents')
  assert.equal(Install.checkListing([...ok, line('-rw-r--r--', top + '/../x')].join('\n'), top), 'setup.error.contents')
  assert.equal(Install.checkListing([...ok, line('-rw-r--r--', '/etc/x')].join('\n'), top), 'setup.error.contents')
  assert.equal(Install.checkListing('garbage', top), 'setup.error.contents')
})

test('every message key has English text', () => {
  const strings = JSON.parse(readFileSync(new URL('../i18n/en.json', import.meta.url), 'utf8'))
  const keys = ['setup.error.lock', 'setup.error.processor', 'setup.error.size', 'setup.error.checksum', 'setup.error.contents',
    'setup.error.catalog', Install.failure({ name: 'download' }), Install.failure({ name: 'unpack' }),
    ...['prepare', 'download', 'checksum', 'unpack'].map(name => Install.describe({ name }))]
  for (const key of keys) assert.equal(typeof strings[key], 'string', key)
  assert.equal(Install.megabytes(70162998), 67)
})
