// Every text key the plugin uses has English text, and no text is left unused.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const read = file => readFileSync(new URL('../' + file, import.meta.url), 'utf8')
const strings = JSON.parse(read('i18n/en.json'))
const sources = ['Converter.qml', 'FormatsWindow.qml', 'BarWidget.qml', 'EngineInstall.js', 'FileeModel.js'].map(read).join('\n')
const used = new Set([...sources.matchAll(/"((?:bar|center|slice|setup|error|picker|formats)\.[A-Za-z.]+)"/g)].map(m => m[1]))

test('every key used in the plugin is in i18n/en.json', () => {
  for (const key of used) assert.ok(key in strings, key)
})

test('every key in i18n/en.json is used', () => {
  for (const key of Object.keys(strings)) assert.ok(used.has(key), key)
})

test('counted strings have the English plural forms', () => {
  for (const [key, value] of Object.entries(strings)) {
    if (typeof value === 'string') continue
    assert.deepEqual(Object.keys(value).sort(), ['one', 'other'], key)
  }
})
