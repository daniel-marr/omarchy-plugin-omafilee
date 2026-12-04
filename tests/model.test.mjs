// Unit tests for FileeModel.js, run under Node: node --test tests/
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { load, plain } from './load.mjs'

const Model = load('FileeModel.js', ['RING_SLICES', 'MORE', 'parseCatalog', 'selectWheel', 'parseTools', 'missingTools',
  'toolName', 'toolNames', 'toolLinks', 'isToolSite', 'escapeHtml', 'availability', 'wheelAvailability', 'previewSlices', 'wheelFormats', 'candidates', 'defaultOrder', 'listOrder', 'enabledIds', 'withOrder', 'parseChoices', 'defaultIds', 'isEnabled', 'withChoice', 'withoutWheel',
  'enabledSlices', 'faceCount', 'faceSlices', 'nextFace', 'faceAfter', 'hitTest', 'urlToPath', 'formatForPath', 'toFiles', 'pickedPaths', 'checkedFiles', 'placeArgs', 'placedResult', 'commonFormat', 'isLiteralPath',
  'convertArgs', 'usableArea', 'placementOf', 'isDefaultPlacement', 'parsePlacement', 'pointFor', 'placementLua', 'parseEvent', 'overallProgress', 'parseResult', 'summarize'])

// A small catalogue in the shape engine/catalog writes.
const catalogJson = JSON.stringify({
  schema: 2,
  engine: 'test-1',
  formats: [
    { id: 'png', name: 'PNG', category: 'image', extensions: ['png'] },
    { id: 'jpg', name: 'JPG', category: 'image', extensions: ['jpg', 'jpeg'] },
    { id: 'pdf', name: 'PDF', category: 'pdf', extensions: ['pdf'] },
    { id: 'doc', name: 'DOC', category: 'document', extensions: ['doc'] },
    { id: 'odt', name: 'ODT', category: 'document', extensions: ['odt'] },
    { id: 'eps', name: 'EPS', category: 'vector', extensions: ['eps'] },
    { id: 'tar.gz', name: 'TAR.GZ', category: 'archive', extensions: ['tar.gz', 'tgz'] },
    { id: 'gz', name: 'GZ', category: 'archive', extensions: ['gz'] },
    { id: 'zip', name: 'ZIP', category: 'archive', extensions: ['zip'] },
    { id: 'bad id!', name: 'x', category: 'image', extensions: ['bad'] },
  ],
  // Each preset's file types, keyed by what they need ("" nothing extra).
  presets: [
    { id: 'to-png', name: 'PNG', target: 'png', uses: { '': ['png', 'jpg', 'eps'] } },
    { id: 'to-jpg', name: 'JPG', target: 'jpg', uses: { '': ['png', 'jpg'] } },
    { id: 'to-pdf', name: 'PDF', target: 'pdf', uses: { '': ['png', 'jpg', 'odt'], 'libreoffice': ['doc'] } },
    { id: 'to-odt', name: 'ODT', target: 'odt', uses: { 'libreoffice|pandoc': ['png'], 'libreoffice': ['doc'] } },
    { id: 'to-eps', name: 'EPS', target: 'eps', uses: { 'ghostscript': ['eps', 'png', 'jpg'], 'ghostscript+libreoffice': ['doc'] } },
    { id: 'half-size', name: 'Half size', target: '*', uses: { '': ['png', 'jpg'], 'bad need!': ['pdf'] } },
    { id: 'zip-all', name: 'One ZIP', target: 'zip', any: true },
    { id: 'jpg-70', name: 'JPG 70%', target: 'jpg', uses: { '': ['png', 'jpg', 'nowhere'] } },
    // Windows-only in Filee: applies to nothing here.
    { id: 'caption', name: 'Caption', target: 'srt', uses: {} },
    // Out of order on purpose: the list groups them.
    { id: 'rotate-right', name: 'Rotate right', target: '*', uses: { '': ['png', 'jpg'] } },
    { id: 'flip-vertical', name: 'Flip vertical', target: '*', uses: { '': ['png', 'jpg'] } },
    { id: 'rotate-left', name: 'Rotate left', target: '*', uses: { '': ['png', 'jpg'] } },
  ],
  wheels: [
    { id: 'images', name: 'Images', extensions: ['png', 'jpg', 'jpeg'], mixed: false, front: ['to-png', 'to-jpg', 'to-pdf', 'nope'], back: ['half-size', 'zip-all', 'to-png', 'caption'] },
    { id: 'vector', name: 'Vector', extensions: ['eps'], mixed: false, front: ['to-png', 'to-eps'], back: [] },
    { id: 'office', name: 'Documents', extensions: ['doc', 'odt'], mixed: false, front: ['to-pdf'], back: [] },
    { id: 'mix-img', name: 'Pictures and PDFs', extensions: ['png', 'pdf'], mixed: true, front: ['to-pdf'], back: [] },
    { id: 'mixed', name: 'Mixed files', extensions: [], mixed: true, front: ['zip-all'], back: [] },
  ],
  tools: ['libreoffice', 'pandoc', 'ghostscript'],
})
const catalog = Model.parseCatalog(catalogJson)
const files = paths => Model.toFiles(paths, catalog.extMap)
const wheel = id => catalog.wheels.find(w => w.id === id)
const ids = slices => plain(slices).map(s => s.id)

test('parseCatalog keeps what is well formed and refuses the rest', () => {
  assert.equal(catalog.ok, true)
  assert.equal(catalog.engine, 'test-1')
  assert.equal(catalog.extMap.jpeg, 'jpg')
  assert.equal('bad id!' in catalog.formats, false)
  // Unknown preset ids leave a wheel; a back slice already on the front is not repeated.
  assert.deepEqual(plain(wheel('images').front), ['to-png', 'to-jpg', 'to-pdf'])
  assert.deepEqual(plain(wheel('images').back), ['half-size', 'zip-all', 'caption'])
  assert.equal(catalog.presetById['to-odt'].uses.png, 'libreoffice|pandoc')
  // Unknown formats and malformed needs are dropped.
  assert.deepEqual(plain(catalog.presetById['jpg-70'].uses), { png: '', jpg: '' })
  assert.deepEqual(plain(catalog.presetById['half-size'].uses), { png: '', jpg: '' })
  for (const text of ['', 'nope', '[]', '{"schema":1}', JSON.stringify({ schema: 2, formats: [], presets: [], wheels: [] })])
    assert.equal(Model.parseCatalog(text).ok, false)
})

test('formatForPath prefers the longest extension', () => {
  assert.equal(Model.formatForPath('/x/a.TAR.GZ', catalog.extMap), 'tar.gz')
  assert.equal(Model.formatForPath('/x/a.gz', catalog.extMap), 'gz')
  assert.equal(Model.formatForPath('/x/README', catalog.extMap), '')
})

test('toFiles dedupes and drops relative paths', () => {
  assert.deepEqual(plain(files(['/a/x.png', '/a/x.png', 'rel.png', '-rf'])), [{ path: '/a/x.png', name: 'x.png', format: 'png' }])
})

test('commonFormat names files by their shared type', () => {
  assert.equal(Model.commonFormat(files(['/a.png'])), 'png')
  assert.equal(Model.commonFormat(files(['/a.png', '/b.PNG'])), 'png')
  assert.equal(Model.commonFormat(files(['/a.png', '/b.pdf'])), '')
  assert.equal(Model.commonFormat(files(['/a.xyz'])), '')
  assert.equal(Model.commonFormat([]), '')
})

test('urlToPath takes only local file URLs, and keeps the path exactly', () => {
  assert.equal(Model.urlToPath('file:///home/d/My%20File.png'), '/home/d/My File.png')
  assert.equal(Model.urlToPath('file://localhost/home/d/a.png'), '/home/d/a.png')
  assert.equal(Model.urlToPath('file://LOCALHOST/home/d/a.png'), '/home/d/a.png')
  // Another host's file is not this machine's file of the same path.
  assert.equal(Model.urlToPath('file://server/etc/passwd'), '')
  assert.equal(Model.urlToPath('file://server'), '')
  assert.equal(Model.urlToPath('https://example.com/a'), '')
  // Spaces at either end are part of the name.
  assert.equal(Model.urlToPath('file:///home/d/%20report.pdf%20'), '/home/d/ report.pdf ')
  assert.equal(Model.urlToPath('file:///home/d/a%00.png'), '')
  assert.equal(Model.urlToPath('file:///home/%E0%A4%A'), '')
})

test('pickedPaths keeps file boundaries from the chooser', () => {
  // A name with a newline arrives encoded, as one URI and one file.
  assert.deepEqual(plain(Model.pickedPaths('file:///home/d/a%0Ab.png\nfile:///home/d/c.png\n')), ['/home/d/a\nb.png', '/home/d/c.png'])
  assert.deepEqual(plain(Model.pickedPaths('')), [])
  // Anything but local file URIs refuses the whole answer.
  assert.equal(Model.pickedPaths('/home/d/a.png'), null)
  assert.equal(Model.pickedPaths('file:///home/d/a.png\nb.png'), null)
  assert.equal(Model.pickedPaths('file://server/home/d/a.png'), null)
})

test('toFiles keeps names exactly and drops what is not an absolute path', () => {
  const list = files(['/a/ report.pdf ', '', 'rel.png', '/a/x\u0000.png', '/a/ report.pdf '])
  assert.deepEqual(plain(list).map(f => f.path), ['/a/ report.pdf '])
})

test('checkedFiles is all or nothing, and copies stay in staging', () => {
  const list = files(['/shared/photo.png', '/shared/b.png'])
  const staging = '/home/u/.cache/omafilee/staging/1'
  const folder = ['2049', '18446744073709551557']
  const answer = files => JSON.stringify({ staged: true, results: staging + '/out', files })
  const entry = (path, use, ok, mode = 0o644) => ({ path, use, ok, dir: '/shared', folder, mode })
  const good = Model.checkedFiles(list, answer([
    entry('/shared/photo.png', '/shared/photo.png', true),
    entry('/shared/b.png', staging + '/1/b.png', true, 0o600)]), staging)
  assert.equal(good.ok, true)
  assert.equal(good.staged, true)
  assert.deepEqual(plain(good.files).map(f => f.use), ['/shared/photo.png', staging + '/1/b.png'])
  assert.equal(good.results, staging + '/out')
  // A 64-bit inode stays exact, and results get no more than every input allows.
  assert.deepEqual(plain(good.folder), folder)
  assert.equal(good.mode, 0o600)
  // One refused: nothing.
  assert.equal(Model.checkedFiles(list, answer([
    entry('/shared/photo.png', '/shared/photo.png', true),
    entry('/shared/b.png', '/shared/b.png', false)]), staging).ok, false)
  // A "use" outside staging that isn't the file itself: nothing.
  assert.equal(Model.checkedFiles(list, answer([
    entry('/shared/photo.png', '/etc/passwd', true),
    entry('/shared/b.png', staging + '/1/b.png', true)]), staging).ok, false)
  // No folder identity, or results outside staging: nothing.
  assert.equal(Model.checkedFiles(list, answer([
    { path: '/shared/photo.png', use: '/shared/photo.png', ok: true, dir: '/shared', mode: 0o644 },
    entry('/shared/b.png', staging + '/1/b.png', true)]), staging).ok, false)
  assert.equal(Model.checkedFiles(list, JSON.stringify({ staged: true, results: '/shared', files: [
    entry('/shared/photo.png', '/shared/photo.png', true),
    entry('/shared/b.png', staging + '/1/b.png', true)] }), staging).ok, false)
  // Missing, reordered or unreadable answers: nothing.
  assert.equal(Model.checkedFiles(list, answer([entry('/shared/photo.png', '/shared/photo.png', true)]), staging).ok, false)
  assert.equal(Model.checkedFiles(list, 'nope', staging).ok, false)
  // A copy that couldn't be made says so.
  const full = Model.checkedFiles(list, JSON.stringify({ staged: true, stagingFailed: true, files: [] }), staging)
  assert.equal(full.ok, false)
  assert.equal(full.error, 'error.staging')
})

test('checkedFiles allows copies only from one folder', () => {
  const staging = '/c/staging/1'
  const answer = (staged, files) => JSON.stringify({ staged, results: staged ? staging + '/out' : '', files })
  const entry = (path, use, folder, dir = path.slice(0, path.lastIndexOf('/'))) => ({ path, use, ok: true, dir, folder, mode: 0o644 })
  const same = files(['/shared/a.png', '/shared/b.png'])
  const ok = Model.checkedFiles(same, answer(true, [
    entry('/shared/a.png', staging + '/0/a.png', ['1', '5']),
    entry('/shared/b.png', staging + '/1/b.png', ['1', '5'])]), staging)
  assert.equal(ok.ok, true)
  const mixed = files(['/shared/a.png', '/home/u/b.png'])
  const refused = Model.checkedFiles(mixed, answer(true, [
    entry('/shared/a.png', staging + '/0/a.png', ['1', '5']),
    entry('/home/u/b.png', '/home/u/b.png', ['1', '9'])]), staging)
  assert.equal(refused.ok, false)
  assert.equal(refused.error, 'error.oneFolder')
  // The same name, but found in different folders (one reached by a link): refused too.
  const linked = Model.checkedFiles(same, answer(true, [
    entry('/shared/a.png', staging + '/0/a.png', ['1', '5']),
    entry('/shared/b.png', staging + '/1/b.png', ['1', '6'], '/elsewhere')]), staging)
  assert.equal(linked.error, 'error.oneFolder')
  // Links from one folder to files in another: placed where the files were found.
  const viaLinks = Model.checkedFiles(files(['/home/u/a.png', '/home/u/b.png']), answer(true, [
    entry('/home/u/a.png', staging + '/0/a.png', ['1', '7'], '/home/u/photos'),
    entry('/home/u/b.png', staging + '/1/b.png', ['1', '7'], '/home/u/photos')]), staging)
  assert.equal(viaLinks.ok, true)
  assert.equal(viaLinks.dir, '/home/u/photos')
  // No folder path: nothing.
  assert.equal(Model.checkedFiles(same, JSON.stringify({ staged: true, results: staging + '/out', files: [
    { path: '/shared/a.png', use: staging + '/0/a.png', ok: true, folder: ['1', '5'], mode: 0o644 },
    entry('/shared/b.png', staging + '/1/b.png', ['1', '5'])] }), staging).ok, false)
  // Nothing copied: several folders are fine, each result beside its file.
  assert.equal(Model.checkedFiles(mixed, answer(false, [
    entry('/shared/a.png', '/shared/a.png', ['1', '5']),
    entry('/home/u/b.png', '/home/u/b.png', ['1', '9'])]), staging).ok, true)
})

test('convertArgs converts copies into the private results folder', () => {
  const list = [{ path: '/shared/b.png', use: '/c/staging/1/b.png', format: 'png' }]
  assert.deepEqual([...Model.convertArgs(list, 'to-webp', '/c/staging/1/out')],
    ['convert', '/c/staging/1/b.png', '--output', '/c/staging/1/out', '--preset', 'to-webp', '--json'])
})

test('placeArgs names the originals folder, its identity and the allowed mode', () => {
  // The folder the file was found in, not the link's: /home/u/link.png -> photos/b.png.
  const checked = { results: '/c/s/out', files: [{ path: '/home/u/link.png' }], dir: '/home/u/photos', folder: ['1', '5'], mode: 0o640 }
  assert.deepEqual([...Model.placeArgs(checked)], ['--place', '/c/s/out', '/home/u/photos', '1', '5', String(0o640)])
})

test('placedResult reports placed paths, and fails what was not placed', () => {
  const parsed = { ok: true, error: '', files: [
    { source: '/c/s/0/a.png', state: 'done', outputs: ['/c/s/out/a.webp'], error: '', needs: [] },
    { source: '/c/s/1/b.pdf', state: 'done', outputs: ['/c/s/out/b/p1.png', '/c/s/out/b/p2.png'], error: '', needs: [] },
    { source: '/c/s/2/c.png', state: 'done', outputs: ['/c/s/out/c.webp'], error: '', needs: [] },
    { source: '/c/s/3/d.png', state: 'failed', outputs: [], error: 'bad', needs: [] }] }
  const place = JSON.stringify({ placed: { '/c/s/out/a.webp': '/shared/a (2).webp', '/c/s/out/b': '/shared/b' },
    failed: ['/c/s/out/c.webp'], folderChanged: false })
  const out = plain(Model.placedResult(parsed, place, '/c/s/out', 'not placed'))
  assert.deepEqual(out.files.map(f => f.state), ['done', 'done', 'failed', 'failed'])
  assert.deepEqual(out.files[0].outputs, ['/shared/a (2).webp'])
  assert.deepEqual(out.files[1].outputs, ['/shared/b/p1.png', '/shared/b/p2.png'])
  assert.equal(out.files[2].error, 'not placed')
  assert.equal(out.files[3].error, 'bad')
  // An unreadable answer places nothing.
  assert.deepEqual(plain(Model.placedResult(parsed, '', '/c/s/out', 'x')).files.map(f => f.state),
    ['failed', 'failed', 'failed', 'failed'])
  // An output Filee reports outside the results folder isn't trusted either.
  const outside = { ok: true, error: '', files: [{ source: 's', state: 'done', outputs: ['/shared/x.webp'], error: '', needs: [] }] }
  assert.equal(Model.placedResult(outside, place, '/c/s/out', 'x').files[0].state, 'failed')
})

test('selectWheel follows Filee ProfileSelector', () => {
  const pick = paths => Model.selectWheel(catalog.wheels, files(paths)).id
  assert.equal(pick(['/a.png', '/b.JPG']), 'images')
  assert.equal(pick(['/a.png', '/b.pdf']), 'mix-img')
  assert.equal(pick(['/a.png', '/b.zip']), 'mixed')
  assert.equal(pick(['/x.unknown']), 'mixed')
})

test('missingTools reads "either" and "both"', () => {
  assert.deepEqual(plain(Model.missingTools('', [])), [])
  assert.deepEqual(plain(Model.missingTools('libreoffice|pandoc', ['pandoc'])), [])
  assert.deepEqual(plain(Model.missingTools('libreoffice|pandoc', [])), ['libreoffice'])
  assert.deepEqual(plain(Model.missingTools('ghostscript+libreoffice', ['libreoffice'])), ['ghostscript'])
  assert.deepEqual(plain(Model.missingTools('ghostscript+libreoffice', ['ghostscript', 'libreoffice'])), [])
})

test('tool names', () => {
  assert.equal(Model.toolName('ffmpeg'), 'FFmpeg')
  assert.equal(Model.toolNames(['libreoffice', 'ghostscript', 'other']), 'LibreOffice, Ghostscript, other')
})

test('tool links name fixed sites and nothing else', () => {
  assert.equal(Model.toolLinks(['pandoc', '<b>x</b>']), '<a href="https://pandoc.org/">Pandoc</a>, &lt;b&gt;x&lt;/b&gt;')
  assert.equal(Model.isToolSite('https://calibre-ebook.com/'), true)
  assert.equal(Model.isToolSite('https://example.com/'), false)
  assert.equal(Model.escapeHtml('a<"&>'), 'a&lt;&quot;&amp;&gt;')
})

test('parseTools lists what the engine can use', () => {
  const text = JSON.stringify({ engines: [{ id: 'ffmpeg', status: 'owncopy' }, { id: 'pandoc', status: 'notinstalled' }, { id: 7, status: 'x' }] })
  assert.deepEqual(plain(Model.parseTools(text)), ['ffmpeg'])
  assert.equal(Model.parseTools('nope'), null)
})

test('availability is ready, waiting on tools, or impossible', () => {
  const state = (formats, preset, installed) => plain(Model.availability(catalog, formats, catalog.presetById[preset], installed))
  assert.deepEqual(state(['png'], 'to-jpg', []), { state: 'ready', missing: [] })
  assert.deepEqual(state(['png'], 'to-eps', []), { state: 'needs', missing: ['ghostscript'] })
  assert.deepEqual(state(['png'], 'to-eps', ['ghostscript']), { state: 'ready', missing: [] })
  // As Filee judges a slice: usable when one of the files can be converted.
  assert.deepEqual(state(['doc', 'png'], 'to-eps', []), { state: 'needs', missing: ['ghostscript'] })
  assert.deepEqual(state(['doc'], 'to-eps', []), { state: 'needs', missing: ['ghostscript', 'libreoffice'] })
  assert.equal(state(['doc', 'odt'], 'to-pdf', []).state, 'ready')
  assert.deepEqual(state(['odt'], 'to-png', []), { state: 'none', missing: [] })
  assert.equal(state(['odt'], 'half-size', []).state, 'none')
  assert.equal(state(['png'], 'caption', []).state, 'none')
  // Packs anything.
  assert.equal(state(['odt'], 'zip-all', []).state, 'ready')
})

test('enabledSlices are the default wheel, less what cannot apply', () => {
  const slices = Model.enabledSlices(catalog, wheel('images'), {}, files(['/a.png']), [])
  assert.deepEqual(ids(slices), ['to-jpg', 'to-png', 'to-pdf', 'half-size', 'rotate-left', 'rotate-right', 'zip-all'])
  const doc = Model.enabledSlices(catalog, wheel('office'), {}, files(['/a.doc']), [])
  assert.deepEqual(plain(doc), [{ id: 'to-pdf', name: 'PDF', target: 'pdf', state: 'needs', missing: ['libreoffice'] }])
})

test('wheelAvailability judges a wheel by its best format', () => {
  const state = (w, preset, installed = []) => plain(Model.wheelAvailability(catalog, wheel(w), catalog.presetById[preset], installed))
  assert.equal(state('images', 'to-jpg').state, 'ready')
  assert.deepEqual(state('images', 'to-eps'), { state: 'needs', missing: ['ghostscript'] })
  // odt reaches PDF without tools, so the documents wheel does too.
  assert.equal(state('office', 'to-pdf').state, 'ready')
  assert.deepEqual(state('office', 'to-eps'), { state: 'needs', missing: ['ghostscript', 'libreoffice'] })
  assert.equal(state('mixed', 'to-eps').state, 'ready')
})

test('previewSlices show every switched-on conversion of a wheel', () => {
  const choices = Model.withChoice(wheel('images'), {}, 'to-eps', true, Model.defaultIds(catalog, wheel('images'), []))
  assert.deepEqual(plain(Model.previewSlices(catalog, wheel('images'), choices, [])).map(s => s.id + ':' + s.state),
    ['to-jpg:ready', 'to-png:ready', 'to-pdf:ready', 'half-size:ready', 'rotate-left:ready', 'rotate-right:ready', 'zip-all:ready', 'to-eps:needs'])
})

test('inactive conversions are off by default, and on once their tool is there', () => {
  const vector = wheel('vector')
  assert.deepEqual(plain(Model.defaultIds(catalog, vector, [])), ['to-png'])
  assert.deepEqual(plain(Model.defaultIds(catalog, vector, ['ghostscript'])), ['to-png', 'to-eps'])
  assert.deepEqual(ids(Model.enabledSlices(catalog, vector, {}, files(['/a.eps']), [])), ['to-png'])
  assert.deepEqual(ids(Model.enabledSlices(catalog, vector, {}, files(['/a.eps']), ['ghostscript'])), ['to-png', 'to-eps'])
  // Switched on by hand while inactive: shown, faded.
  const on = Model.withChoice(vector, {}, 'to-eps', true, Model.defaultIds(catalog, vector, []))
  assert.deepEqual(plain(Model.previewSlices(catalog, vector, on, [])).map(s => s.id + ':' + s.state), ['to-png:ready', 'to-eps:needs'])
})

test('switches are kept as differences from the defaults', () => {
  const images = wheel('images')
  const defaults = Model.defaultIds(catalog, images, [])
  let choices = Model.withChoice(images, {}, 'to-eps', true, defaults)
  choices = Model.withChoice(images, choices, 'to-jpg', false, defaults)
  assert.deepEqual(plain(choices), { images: { on: ['to-eps'], off: ['to-jpg'], order: [] } })
  assert.equal(Model.isEnabled(images, choices, 'to-eps', defaults), true)
  assert.equal(Model.isEnabled(images, choices, 'to-jpg', defaults), false)
  assert.equal(Model.isEnabled(images, choices, 'to-png', defaults), true)
  assert.equal(Model.isEnabled(images, choices, 'to-odt', defaults), false)
  assert.deepEqual(ids(Model.enabledSlices(catalog, images, choices, files(['/a.png']), [])),
    ['to-png', 'to-pdf', 'half-size', 'rotate-left', 'rotate-right', 'zip-all', 'to-eps'])
  // Back to the default: nothing left to remember.
  choices = Model.withChoice(images, choices, 'to-eps', false, defaults)
  choices = Model.withChoice(images, choices, 'to-jpg', true, defaults)
  assert.deepEqual(plain(choices), {})
  assert.deepEqual(plain(Model.withoutWheel({ images: { on: ['a'], off: [], order: [] }, office: { on: [], off: ['b'], order: [] } }, 'images')),
    { office: { on: [], off: ['b'], order: [] } })
})

test('parseChoices drops anything malformed', () => {
  assert.deepEqual(plain(Model.parseChoices('nope')), {})
  assert.deepEqual(plain(Model.parseChoices('[1]')), {})
  assert.deepEqual(plain(Model.parseChoices(JSON.stringify({
    images: { on: ['to-eps', 5, 'bad id'], off: ['to-jpg', 'to-eps'], order: ['to-pdf', 'to-pdf', 7] }, 'bad id': { on: ['x'] }, empty: { on: [], off: [] },
  }))), { images: { on: ['to-eps'], off: ['to-jpg'], order: ['to-pdf'] } })
})

test('candidates are every conversion that applies to the wheel', () => {
  assert.deepEqual(plain(Model.candidates(catalog, wheel('images'), [])).sort(),
    ['flip-vertical', 'half-size', 'jpg-70', 'rotate-left', 'rotate-right', 'to-eps', 'to-jpg', 'to-odt', 'to-pdf', 'to-png', 'zip-all'])
  assert.deepEqual(plain(Model.candidates(catalog, wheel('mixed'), [])), ['zip-all'])
})

test('defaults are our picks that work, topped up from Filee, ten at most', () => {
  // Images picks JPG first; WEBP, Merge PDF and the rest aren't in this catalogue; One ZIP comes from Filee's faces.
  assert.deepEqual(plain(Model.defaultIds(catalog, wheel('images'), [])),
    ['to-jpg', 'to-png', 'to-pdf', 'half-size', 'rotate-left', 'rotate-right', 'zip-all'])
  const many = Array.from({ length: 14 }, (_, i) => ({ id: 'p' + i, name: 'P' + i, target: 'png', uses: { '': ['png'] } }))
  const big = Model.parseCatalog(JSON.stringify({ schema: 2, formats: [{ id: 'png', name: 'PNG', category: 'image', extensions: ['png'] }],
    presets: many, wheels: [{ id: 'unlisted', name: 'U', extensions: ['png'], front: many.map(p => p.id), back: [] }] }))
  assert.deepEqual(plain(Model.defaultIds(big, big.wheels[0], [])), many.slice(0, 10).map(p => p.id))
})

test('the list keeps related conversions together after the defaults', () => {
  // Same kind as the wheel first (JPG 70%), then turning (Flip), then by what they make.
  assert.deepEqual(plain(Model.defaultOrder(catalog, wheel('images'), [])),
    ['to-jpg', 'to-png', 'to-pdf', 'half-size', 'rotate-left', 'rotate-right', 'zip-all', 'jpg-70', 'flip-vertical', 'to-eps', 'to-odt'])
})

test('a dragged order is the ring order', () => {
  const images = wheel('images')
  const base = Model.defaultOrder(catalog, images, [])
  // Only the dragged part is kept; the rest follows in its default order.
  const choices = Model.withOrder(images, {}, ['to-pdf', 'jpg-70', 'to-jpg'], base)
  assert.deepEqual(plain(choices.images.order), ['to-pdf', 'jpg-70', 'to-jpg'])
  assert.deepEqual(plain(Model.listOrder(catalog, images, choices, [])),
    ['to-pdf', 'jpg-70', 'to-jpg', 'to-png', 'half-size', 'rotate-left', 'rotate-right', 'zip-all', 'flip-vertical', 'to-eps', 'to-odt'])
  // jpg-70 is off, so the ring skips it.
  assert.deepEqual(plain(Model.enabledIds(catalog, images, choices, [])),
    ['to-pdf', 'to-jpg', 'to-png', 'half-size', 'rotate-left', 'rotate-right', 'zip-all'])
  // Dragged back to the default order: nothing kept.
  assert.deepEqual(plain(Model.withOrder(images, choices, base.slice(0, 7), base)), {})
  // An order naming conversions that no longer exist ignores them.
  const stale = { images: { on: [], off: [], order: ['gone', 'to-png'] } }
  assert.equal(Model.listOrder(catalog, images, stale, [])[0], 'to-png')
})

test('a face shows ten; more than ten is nine and More, first page full', () => {
  // Thirteen: nine and More on the first page, the other four and More on the second.
  const thirteen = Array.from({ length: 13 }, (_, i) => ({ id: 'p' + i }))
  assert.deepEqual(ids(Model.faceSlices(thirteen, 0)), ['p0', 'p1', 'p2', 'p3', 'p4', 'p5', 'p6', 'p7', 'p8', 'more'])
  assert.deepEqual(ids(Model.faceSlices(thirteen, 1)), ['p9', 'p10', 'p11', 'p12', 'more'])
  const many = Array.from({ length: 25 }, (_, i) => ({ id: 'p' + i }))
  assert.equal(Model.RING_SLICES, 10)
  assert.equal(Model.faceCount(10), 1)
  assert.equal(Model.faceCount(11), 2)
  assert.equal(Model.faceCount(25), 3)
  assert.equal(Model.faceSlices(many.slice(0, 10), 0).length, 10)
  const first = Model.faceSlices(many, 0)
  assert.equal(first.length, 10)
  assert.equal(first[9].state, Model.MORE)
  assert.deepEqual(ids(Model.faceSlices(many, 2)), ['p18', 'p19', 'p20', 'p21', 'p22', 'p23', 'p24', 'more'])
  // Turning past the last face comes back to the first.
  assert.deepEqual(ids(Model.faceSlices(many, 3)), ids(first))
})

test('the dial starts on its first page and only More turns it', () => {
  // Thirteen conversions: two pages. Wherever it was, these all go back to the first, full page.
  for (const event of ['open', 'files', 'wheel', 'preview'])
    assert.equal(Model.faceAfter(event, 1, 2), 0, event)
  // More and the mouse wheel: the next page, wrapping round.
  assert.equal(Model.faceAfter('turn', 0, 2), 1)
  assert.equal(Model.faceAfter('turn', 1, 2), 0)
  assert.equal(Model.faceAfter('turn', 1, 3), 2)
  assert.equal(Model.faceAfter('turn', 0, 1), 0)
  // Switched some off: stay if the page still exists, else the first.
  assert.equal(Model.faceAfter('fewer', 1, 2), 1)
  assert.equal(Model.faceAfter('fewer', 2, 2), 0)
  assert.equal(Model.nextFace(4, 5), 0)
})

test('hitTest finds centre, slices clockwise from the top, and outside', () => {
  assert.equal(Model.hitTest(100, 100, 100, 100, 40, 90, 4).kind, 'center')
  assert.equal(Model.hitTest(100, 100, 100, 35, 40, 90, 4).index, 0)
  assert.equal(Model.hitTest(100, 100, 165, 100, 40, 90, 4).index, 1)
  assert.equal(Model.hitTest(100, 100, 100, 165, 40, 90, 4).index, 2)
  assert.equal(Model.hitTest(100, 100, 35, 100, 40, 90, 4).index, 3)
  assert.equal(Model.hitTest(100, 100, 100, 5, 40, 90, 4).kind, 'outside')
  assert.equal(Model.hitTest(100, 100, 100, 35, 40, 90, 0).kind, 'ring')
})

test('convertArgs uses the preset and skips unknown files', () => {
  const list = [{ path: '/a.png', format: 'png' }, { path: '/b', format: '' }]
  assert.deepEqual([...Model.convertArgs(list, 'to-webp')], ['convert', '/a.png', '--preset', 'to-webp', '--json'])
})

test('convertArgs never passes wildcard characters to Filee', () => {
  assert.equal(Model.isLiteralPath('/a/photo.png'), true)
  assert.equal(Model.isLiteralPath('/a/photo?.png'), false)
  assert.equal(Model.isLiteralPath('/a/*.png'), false)
  const list = [{ path: '/a/*.png', format: 'png' }, { path: '/a/x?.png', format: 'png' }, { path: '/a/b.png', format: 'png' }]
  assert.deepEqual([...Model.convertArgs(list, 'to-webp')], ['convert', '/a/b.png', '--preset', 'to-webp', '--json'])
})

test('progress events add up to one fraction', () => {
  assert.deepEqual(plain(Model.parseEvent('{"event":"progress","source":"/a","fraction":0.25}')), { kind: 'progress', source: '/a', fraction: 0.25 })
  assert.deepEqual(plain(Model.parseEvent('{"event":"file","source":"/a","state":"done"}')), { kind: 'file', source: '/a' })
  assert.equal(Model.parseEvent('{"event":"progress","source":"/a","fraction":7}').fraction, 1)
  assert.equal(Model.parseEvent('filee: not found: /a'), null)
  assert.equal(Model.parseEvent('{"event":"stopped"}'), null)
  assert.equal(Model.overallProgress({ '/a': 1, '/b': 0.5 }, 4), 0.375)
  assert.equal(Model.overallProgress({}, 0), 0)
})

test('parseResult validates and summarize counts', () => {
  assert.equal(Model.parseResult('nope').ok, false)
  const r = Model.parseResult(JSON.stringify({ files: [
    { source: '/a', state: 'done', outputs: ['/a.webp'] },
    { source: '/b', state: 'failed', outputs: [1], error: 'bad', needsEngines: ['libreoffice', 3] },
  ] }))
  const s = Model.summarize(r)
  assert.equal(s.ok, false)
  assert.equal(s.done, 1)
  assert.equal(s.error, 'bad')
  assert.deepEqual(plain(s.needs), ['libreoffice'])
  assert.deepEqual(plain(s.failedSources), ['/b'])
  assert.deepEqual(plain(s.outputs), ['/a.webp'])
})

// The laptop screen here: 2560x1440 at 1.25, 512 px right of the origin, a 26 px bar on top.
const monitor = { x: 512, y: 0, width: 2560, height: 1440, scale: 1.25, reserved: [0, 26, 0, 0], transform: 0 }
const area = Model.usableArea(monitor)
const margin = 20

test('usableArea is the monitor less the bar, in logical pixels', () => {
  assert.deepEqual(plain(area), { left: 512, top: 26, right: 2560, bottom: 1152 })
  assert.deepEqual(plain(Model.usableArea({ ...monitor, transform: 1 })), { left: 512, top: 26, right: 1664, bottom: 2048 })
})

test('placementOf measures from the nearest corner', () => {
  // The default spot, top-right under the bar, hanging its shadow past the edge.
  assert.deepEqual(plain(Model.placementOf({ at: [2225, 15], size: [346, 346] }, monitor, margin)),
    { x: 'right', dx: -11, y: 'top', dy: -11 })
  assert.deepEqual(plain(Model.placementOf({ at: [600, 700], size: [346, 346] }, monitor, margin)),
    { x: 'left', dx: 88, y: 'bottom', dy: 106 })
  // Mostly off the screen: not saved.
  assert.equal(Model.placementOf({ at: [2450, 100], size: [346, 346] }, monitor, margin), null)
  assert.equal(Model.placementOf({ at: [600, -250], size: [346, 346] }, monitor, margin), null)
  assert.equal(Model.placementOf(null, monitor, margin), null)
})

test('the default spot is not a saved position', () => {
  assert.equal(Model.isDefaultPlacement({ x: 'right', dx: -11, y: 'top', dy: -11 }, 20, 9), true)
  assert.equal(Model.isDefaultPlacement({ x: 'right', dx: -10, y: 'top', dy: -12 }, 20, 9), true)
  assert.equal(Model.isDefaultPlacement({ x: 'right', dx: 40, y: 'top', dy: -11 }, 20, 9), false)
  assert.equal(Model.isDefaultPlacement({ x: 'left', dx: -11, y: 'top', dy: -11 }, 20, 9), false)
  assert.equal(Model.isDefaultPlacement(null, 20, 9), false)
})

test('pointFor puts it back where it was, and never off the screen', () => {
  const place = p => plain(Model.pointFor(p, area, 346, 346, margin, 9))
  // The default is the old top-right spot.
  assert.deepEqual(place(null), { x: 2225, y: 15 })
  assert.deepEqual(place({ x: 'left', dx: 88, y: 'bottom', dy: 106 }), { x: 600, y: 700 })
  // Saved on a bigger screen, or edited by hand: pulled back inside, shadow and all.
  assert.deepEqual(place({ x: 'left', dx: 5000, y: 'top', dy: -900 }), { x: 2234, y: 6 })
  assert.deepEqual(place({ x: 'right', dx: -400, y: 'bottom', dy: 3000 }), { x: 2234, y: 6 })
  // Round trip on another monitor: the same corner.
  const big = Model.usableArea({ x: 0, y: 0, width: 3840, height: 2160, scale: 1, reserved: [0, 30, 0, 0], transform: 0 })
  assert.deepEqual(plain(Model.pointFor({ x: 'right', dx: 40, y: 'bottom', dy: 40 }, big, 346, 346, margin, 9)), { x: 3454, y: 1774 })
})

test('parsePlacement and placementLua let only numbers and fixed words through', () => {
  assert.equal(Model.parsePlacement('nope'), null)
  assert.equal(Model.parsePlacement('{"x":"left","dx":1,"y":"middle","dy":2}'), null)
  assert.equal(Model.parsePlacement('{"x":"left","dx":"1","y":"top","dy":2}'), null)
  assert.deepEqual(plain(Model.parsePlacement('{"x":"left","dx":1.6,"y":"top","dy":99999}')), { x: 'left', dx: 2, y: 'top', dy: 10000 })
  assert.equal(Model.placementLua(null), 'nil')
  assert.equal(Model.placementLua({ x: 'right', dx: -11, y: 'top', dy: 30 }), "{ x = 'right', dx = -11, y = 'top', dy = 30 }")
  assert.equal(Model.placementLua({ x: "right'; os.exit() --", dx: 1, y: 'top', dy: 1 }), 'nil')
})
