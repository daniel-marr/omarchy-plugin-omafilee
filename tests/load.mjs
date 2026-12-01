// Loads one of the plugin's `.pragma library` modules into Node.
import { readFileSync } from 'node:fs'
import vm from 'node:vm'

export function load(file, names) {
  const source = readFileSync(new URL('../' + file, import.meta.url), 'utf8').replace(/^\.pragma library\s*$/m, '')
  const out = {}
  vm.runInNewContext(`${source}\nObject.assign(out, { ${names.join(', ')} })`, { out })
  return out
}

// Values made inside the module's context compare by structure, not prototype.
export const plain = value => JSON.parse(JSON.stringify(value))
