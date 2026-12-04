.pragma library

// Pure logic for the donut converter: the engine's catalogue, wheels and the
// user's format switches, slice geometry, and reading the engine's output.
// Kept free of QML so tests/run can exercise it under Node.

// Filee's own limit for one face of a donut, as stored in its wheels.
var MAX_SLICES = 12
// What one face of our ring shows: past this the labels are too small to read.
// More than RING_SLICES conversions: RING_SLICES - 1 of them and "More".
var RING_SLICES = 10
var MAX_TEXT = 4000
// Bounds on what a catalogue or a settings file may make us hold.
var MAX_FORMATS = 2000
var MAX_PRESETS = 1000
var MAX_WHEELS = 100
var MAX_IDS = 400

// The optional tools Filee's conversions can need. OmaFilee never installs them; a
// conversion that needs a missing one is inactive, and names it with a link
// to its website.
var TOOL_NAMES = ({
  "libreoffice": "LibreOffice", "pandoc": "Pandoc", "ghostscript": "Ghostscript", "ffmpeg": "FFmpeg",
  "calibre": "calibre", "tesseract": "Tesseract", "exiftool": "ExifTool", "upscayl-bin": "Upscayl"
})
var TOOL_SITES = ({
  "libreoffice": "https://www.libreoffice.org/", "pandoc": "https://pandoc.org/", "ghostscript": "https://www.ghostscript.com/",
  "ffmpeg": "https://ffmpeg.org/", "calibre": "https://calibre-ebook.com/", "tesseract": "https://github.com/tesseract-ocr/tesseract",
  "exiftool": "https://exiftool.org/", "upscayl-bin": "https://upscayl.org/"
})

var ID = /^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$/

function isId(value) {
  return typeof value === "string" && ID.test(value)
}

function idList(value) {
  return (Array.isArray(value) ? value : []).filter(isId).slice(0, MAX_IDS)
}

function label(value, fallback) {
  var s = typeof value === "string" ? value.trim() : ""
  return s === "" ? fallback : s.slice(0, 80)
}

// ---------------------------------------------------------- catalogue

// catalog.json, written by engine/catalog at build time and shipped inside
// the engine. Returns { ok, error, engine, formats, extMap, presets,
// presetById, wheels, tools }. Each preset carries `uses`: { formatId: need }
// for every format it applies to, where need is "" for nothing extra, else
// the tools ("a|b" either, "a+b" both); or `any` when it takes any file.
// Anything malformed is dropped rather than trusted.
function parseCatalog(text) {
  var bad = { ok: false, error: "The engine's catalogue is unreadable", engine: "", formats: ({}), extMap: ({}),
    presets: [], presetById: ({}), wheels: [], tools: [] }
  var data
  try { data = JSON.parse(String(text || "")) } catch (e) { return bad }
  if (!data || data.schema !== 2 || !Array.isArray(data.formats) || !Array.isArray(data.presets) || !Array.isArray(data.wheels))
    return bad

  var formats = ({})
  var extMap = ({})
  data.formats.slice(0, MAX_FORMATS).forEach(function(f) {
    if (!f || !isId(f.id)) return
    formats[f.id] = { id: f.id, name: label(f.name, f.id.toUpperCase()), category: isId(f.category) ? f.category : "" }
    idList(f.extensions).forEach(function(e) {
      var ext = e.toLowerCase()
      if (!(ext in extMap)) extMap[ext] = f.id
    })
    if (!(f.id in extMap)) extMap[f.id] = f.id
  })

  var presets = []
  var presetById = ({})
  data.presets.slice(0, MAX_PRESETS).forEach(function(p) {
    if (!p || !isId(p.id) || p.id in presetById) return
    var uses = ({})
    var given = p.uses && typeof p.uses === "object" && !Array.isArray(p.uses) ? p.uses : ({})
    Object.keys(given).slice(0, 64).forEach(function(need) {
      if (need !== "" && !/^[a-z0-9-]+([|+][a-z0-9-]+)*$/.test(need)) return
      (Array.isArray(given[need]) ? given[need].slice(0, MAX_FORMATS) : []).forEach(function(format) {
        if (typeof format === "string" && format in formats && !(format in uses)) uses[format] = need
      })
    })
    var preset = { id: p.id, name: label(p.name, p.id), target: typeof p.target === "string" ? p.target.slice(0, 32) : "",
      any: p.any === true, uses: uses }
    presets.push(preset)
    presetById[p.id] = preset
  })

  function known(ids) { return idList(ids).filter(function(id) { return id in presetById }) }
  var wheels = data.wheels.slice(0, MAX_WHEELS).filter(function(w) { return w && isId(w.id) }).map(function(w) {
    var front = known(w.front)
    return {
      id: w.id,
      name: label(w.name, w.id),
      extensions: idList(w.extensions).map(function(e) { return e.toLowerCase() }),
      mixed: w.mixed === true,
      front: front,
      back: known(w.back).filter(function(id) { return front.indexOf(id) < 0 })
    }
  })

  if (presets.length === 0 || wheels.length === 0) return bad
  return { ok: true, error: "", engine: label(data.engine, ""), formats: formats, extMap: extMap, presets: presets,
    presetById: presetById, wheels: wheels, tools: idList(data.tools) }
}

function extensionOf(path) {
  var name = basename(path).toLowerCase()
  var dot = name.lastIndexOf(".")
  return dot > 0 ? name.slice(dot + 1) : ""
}

// Filee's ProfileSelector: the first wheel holding every file's extension,
// then the first mixed wheel whose extensions cover them, then the catch-all.
function selectWheel(wheels, files) {
  var exts = []
  files.forEach(function(f) { var e = extensionOf(f.path); if (exts.indexOf(e) < 0) exts.push(e) })
  function covers(w) { return exts.every(function(e) { return w.extensions.indexOf(e) >= 0 }) }
  var match = null
  if (exts.length > 0) {
    match = wheels.find(function(w) { return !w.mixed && w.extensions.length > 0 && covers(w) })
      || wheels.find(function(w) { return w.mixed && w.extensions.length > 0 && covers(w) })
  }
  return match
    || wheels.find(function(w) { return w.mixed && w.extensions.length === 0 })
    || wheels.find(function(w) { return w.mixed })
    || null
}

// ---------------------------------------------------------- tools

// `filee-cli engines --json`: the ids of the optional tools Filee can use
// now. Returns null when the output can't be read, so the caller keeps what
// it knew.
function parseTools(text) {
  var data
  try { data = JSON.parse(String(text || "")) } catch (e) { return null }
  if (!data || !Array.isArray(data.engines)) return null
  return data.engines.filter(function(e) { return e && isId(e.id) && typeof e.status === "string" && e.status !== "notinstalled" })
    .map(function(e) { return e.id })
}

// A route's need: "" for none, "a|b" when either tool is enough, "a+b" when
// both are needed. Returns the tools still missing; empty means it can run.
function missingTools(need, installed) {
  if (!need) return []
  var have = installed || []
  var options = need.split("|").map(function(option) {
    return option.split("+").filter(function(tool) { return have.indexOf(tool) < 0 })
  })
  options.sort(function(a, b) { return a.length - b.length })
  return options[0]
}

function escapeHtml(text) {
  return String(text).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;")
}

// Tool names as links for a StyledText label, from the fixed tables above.
function toolLinks(ids) {
  return ids.map(function(id) {
    var name = escapeHtml(toolName(id))
    return id in TOOL_SITES ? '<a href="' + TOOL_SITES[id] + '">' + name + "</a>" : name
  }).join(", ")
}

// Only the fixed sites above may be opened from a link.
function isToolSite(url) {
  return Object.keys(TOOL_SITES).some(function(id) { return TOOL_SITES[id] === url })
}

function toolName(id) {
  return id in TOOL_NAMES ? TOOL_NAMES[id] : id
}

function toolNames(ids) {
  return ids.map(toolName).join(", ")
}

// ---------------------------------------------------------- wheels

// What a preset needs for files of these formats, as Filee judges a slice:
// usable when it can convert at least one of them.
//   { state: "ready" }                     works now
//   { state: "needs", missing: [tools] }   works once those tools are installed
//   { state: "none" }                      Filee has no way from these files
function availability(catalog, formatIds, preset, installed) {
  if (preset.any) return { state: "ready", missing: [] }
  var best = null
  for (var i = 0; i < formatIds.length; i++) {
    if (!(formatIds[i] in preset.uses)) continue
    var missing = missingTools(preset.uses[formatIds[i]], installed)
    if (missing.length === 0) return { state: "ready", missing: [] }
    if (best === null || missing.length < best.length) best = missing
  }
  return best ? { state: "needs", missing: best } : { state: "none", missing: [] }
}

function wheelFormats(catalog, wheel) {
  var ids = []
  wheel.extensions.forEach(function(e) {
    var id = catalog.extMap[e]
    if (id && ids.indexOf(id) < 0) ids.push(id)
  })
  return ids
}

// Every conversion offered in a wheel's switch list: each one that applies to
// one of the wheel's formats. A mixed-files wheel has no formats of its own
// and offers Filee's picks for it and what takes any file. Unordered; see
// listOrder.
function candidates(catalog, wheel, installed) {
  var sources = wheelFormats(catalog, wheel)
  if (sources.length === 0) {
    var ids = wheel.front.concat(wheel.back).filter(function(id) { return id in catalog.presetById })
    catalog.presets.forEach(function(p) { if (p.any && ids.indexOf(p.id) < 0) ids.push(p.id) })
    return ids
  }
  return catalog.presets.filter(function(p) { return availability(catalog, sources, p, installed).state !== "none" })
    .map(function(p) { return p.id })
}

// How a preset stands for a wheel as a whole, before any files are dropped:
// as availability() over the wheel's formats. A mixed-files wheel has no
// formats of its own: what Filee put on it counts as ready, and the dropped
// files decide.
function wheelAvailability(catalog, wheel, preset, installed) {
  var sources = wheelFormats(catalog, wheel)
  return sources.length === 0 ? { state: "ready", missing: [] } : availability(catalog, sources, preset, installed)
}

// What a ring shows before the user changes anything: the conversions most
// people want for each file type, in ring order (12 o'clock first, then
// clockwise), related ones side by side. RING_SLICES at most, so the default
// ring is one face. Ours, not Filee's: Filee's donut has two faces and keeps
// tools on them that a one-drop ring can't run. A file type not listed here,
// or a pick that is inactive or unknown, is made up from Filee's own front
// and back faces.
var PICKS = ({
  "images": ["to-jpg", "to-png", "to-webp", "to-pdf", "merge-pdf", "compress-image", "half-size", "rotate-left", "rotate-right", "remove-background"],
  "pdf": ["to-docx", "to-xlsx", "to-png", "to-jpg", "to-txt", "merge-pdf", "pdf-split", "compress-pdf", "pdf-rotate-left", "pdf-rotate-right"],
  "office": ["to-pdf", "to-docx", "to-odt", "to-rtf", "to-txt", "to-md", "to-html", "to-epub", "to-png", "merge-pdf"],
  "spreadsheets": ["to-xlsx", "to-csv", "to-pdf", "to-ods", "to-json", "to-html", "to-md", "to-png", "merge-pdf"],
  "presentations": ["to-pdf", "to-pptx", "to-png", "to-jpg", "to-odp", "pdf-long-image", "to-docx", "to-md", "to-txt", "merge-pdf"],
  "text": ["to-pdf", "to-docx", "to-html", "to-md", "to-txt", "to-epub", "to-odt", "to-rtf", "merge-pdf"],
  "ebooks": ["to-epub", "to-pdf", "to-azw3", "to-mobi", "to-kepub", "to-docx", "to-txt", "to-md", "to-html", "to-fb2"],
  "video": ["to-mp4", "mp4-720", "compress-video", "to-webm", "to-mov", "to-mkv", "to-gif", "to-mp3", "extract-audio", "merge-videos"],
  "audio": ["to-mp3", "mp3-128", "to-m4a", "to-wav", "to-flac", "to-ogg", "to-opus", "to-aac", "compress-audio", "merge-audio"],
  "subtitles": ["to-srt", "to-vtt", "to-ass", "to-smi", "to-lrc", "to-ttml"],
  "vector": ["to-png", "to-jpg", "to-webp", "to-pdf", "to-svg", "to-eps", "to-ico", "to-icns", "to-tiff", "to-dxf"],
  "archives": ["extract", "to-zip", "to-7z", "to-tgz", "to-tar", "zip-all"],
  "cad": ["to-pdf", "to-png", "to-jpg", "to-svg", "to-dxf", "to-dwg"],
  "fonts": ["to-woff2", "to-woff", "to-ttf", "to-otf", "to-eot"],
  "data": ["to-json", "to-csv", "to-xlsx", "to-yaml", "to-xml", "to-toml", "to-html", "to-md"],
  "models": ["to-glb", "to-gltf", "to-stl", "to-obj", "to-3mf", "to-ply", "to-png"],
  "geo": ["to-geojson", "to-kml", "to-kmz", "to-gpx", "to-shp", "to-csv"]
})

// The conversions switched on by default, in ring order: the picks that work
// now, topped up from Filee's faces to RING_SLICES. Nothing that needs a
// missing tool; once it is installed, a pick that needs it comes on.
function defaultIds(catalog, wheel, installed) {
  var out = []
  function add(id) {
    if (out.length >= RING_SLICES || out.indexOf(id) >= 0 || !(id in catalog.presetById)) return
    if (wheelAvailability(catalog, wheel, catalog.presetById[id], installed).state === "ready") out.push(id)
  }
  ;(PICKS[wheel.id] || []).forEach(add)
  wheel.front.concat(wheel.back).forEach(add)
  return out
}

// What kind of conversion a preset is, for keeping related ones together in
// the list: turning, cropping, combining and splitting, other edits that keep
// the format, else the category of what it makes.
function kindOf(catalog, preset) {
  var id = preset.id
  if (/^(pdf-)?rotate-|^flip-/.test(id)) return "turn"
  if (/^crop-/.test(id)) return "crop"
  if (/^merge-|^pdf-split$|^pdf-nup-|^zip-all$|^video-from-images$|^extract($|-frames|-motion)/.test(id)) return "combine"
  var format = catalog.formats[preset.target]
  if (format) return format.category
  return "edit"
}

var KIND_ORDER = ["edit", "turn", "crop", "combine", "image", "vector", "pdf", "document", "spreadsheet", "presentation",
  "text", "hwp", "ebook", "video", "audio", "subtitle", "data", "archive", "font", "cad", "model3d", "geo"]

function compareNames(a, b) {
  return a.localeCompare(b, undefined, { numeric: true, sensitivity: "base" })
}

// The list before the user rearranges it: the default picks in ring order,
// then everything else grouped by kind (the wheel's own kind first) and by
// name within a group, so Rotate left sits by Rotate right and the
// pages-per-sheet run 2, 4, 6, 8, 9.
function defaultOrder(catalog, wheel, installed) {
  var picks = defaultIds(catalog, wheel, installed)
  var sources = wheelFormats(catalog, wheel)
  var own = sources.length > 0 && catalog.formats[sources[0]] ? catalog.formats[sources[0]].category : ""
  function rank(preset) {
    var kind = kindOf(catalog, preset)
    if (kind === own) return -1
    var i = KIND_ORDER.indexOf(kind)
    return i < 0 ? KIND_ORDER.length : i
  }
  var rest = candidates(catalog, wheel, installed).filter(function(id) { return picks.indexOf(id) < 0 })
    .map(function(id) { return catalog.presetById[id] })
  rest.sort(function(a, b) { return rank(a) - rank(b) || compareNames(a.name, b.name) })
  return picks.concat(rest.map(function(p) { return p.id }))
}

// The list in the user's order: the order they dragged it into, then anything
// that has turned up since, in its default place relative to the rest.
function listOrder(catalog, wheel, choices, installed) {
  var base = defaultOrder(catalog, wheel, installed)
  var c = choices[wheel.id]
  if (!c || c.order.length === 0) return base
  var order = c.order.filter(function(id) { return base.indexOf(id) >= 0 })
  return order.concat(base.filter(function(id) { return order.indexOf(id) < 0 }))
}

// The user's choices for a wheel, as differences from the defaults so a newer
// engine's defaults still arrive:
//   { wheelId: { on: [switched on], off: [switched off], order: [dragged order] } }
function parseChoices(text) {
  var data
  try { data = JSON.parse(String(text || "")) } catch (e) { return ({}) }
  var out = ({})
  if (!data || typeof data !== "object" || Array.isArray(data)) return out
  Object.keys(data).slice(0, MAX_WHEELS).forEach(function(id) {
    var c = data[id]
    if (!isId(id) || !c || typeof c !== "object") return
    var on = idList(c.on)
    var off = idList(c.off).filter(function(p) { return on.indexOf(p) < 0 })
    var order = []
    idList(c.order).forEach(function(p) { if (order.indexOf(p) < 0) order.push(p) })
    if (on.length > 0 || off.length > 0 || order.length > 0) out[id] = { on: on, off: off, order: order }
  })
  return out
}

// `defaults` is defaultIds() for the wheel.
function isEnabled(wheel, choices, presetId, defaults) {
  var c = choices[wheel.id]
  if (c && c.on.indexOf(presetId) >= 0) return true
  if (c && c.off.indexOf(presetId) >= 0) return false
  return defaults.indexOf(presetId) >= 0
}

function withWheel(choices, wheelId, c) {
  var out = ({})
  Object.keys(choices).forEach(function(id) { if (id !== wheelId) out[id] = choices[id] })
  if (c.on.length > 0 || c.off.length > 0 || c.order.length > 0) out[wheelId] = c
  return out
}

// A new choices object with one switch thrown.
function withChoice(wheel, choices, presetId, enabled, defaults) {
  var c = choices[wheel.id] || { on: [], off: [], order: [] }
  var isDefault = defaults.indexOf(presetId) >= 0
  var on = c.on.filter(function(id) { return id !== presetId })
  var off = c.off.filter(function(id) { return id !== presetId })
  if (enabled && !isDefault) on.push(presetId)
  if (!enabled && isDefault) off.push(presetId)
  return withWheel(choices, wheel.id, { on: on, off: off, order: c.order })
}

// A new choices object with the list in this order. An order that matches
// the default one is not kept.
function withOrder(wheel, choices, ids, base) {
  var c = choices[wheel.id] || { on: [], off: [], order: [] }
  var same = base.slice(0, ids.length).every(function(id, i) { return id === ids[i] })
  return withWheel(choices, wheel.id, { on: c.on, off: c.off, order: same ? [] : ids.slice(0, MAX_IDS) })
}

function withoutWheel(choices, wheelId) {
  return withWheel(choices, wheelId, { on: [], off: [], order: [] })
}

// The switched-on conversions of a wheel in list order, which is ring order.
function enabledIds(catalog, wheel, choices, installed) {
  var defaults = defaultIds(catalog, wheel, installed)
  var ids = listOrder(catalog, wheel, choices, installed).filter(function(id) { return isEnabled(wheel, choices, id, defaults) })
  var c = choices[wheel.id]
  if (c) c.on.forEach(function(id) { if (ids.indexOf(id) < 0 && id in catalog.presetById) ids.push(id) })
  return ids
}

// The switched-on conversions of a wheel that can apply to these files, as
// slices { id, name, target, state, missing }, in ring order.
function enabledSlices(catalog, wheel, choices, files, installed) {
  if (!wheel) return []
  var sources = []
  files.forEach(function(f) { if (f.format !== "" && sources.indexOf(f.format) < 0) sources.push(f.format) })
  var slices = []
  enabledIds(catalog, wheel, choices, installed).forEach(function(id) {
    var preset = catalog.presetById[id]
    var a = availability(catalog, sources, preset, installed)
    if (a.state !== "none") slices.push({ id: id, name: preset.name, target: preset.target, state: a.state, missing: a.missing })
  })
  return slices
}

// Every switched-on conversion of a wheel, as the Formats window previews it
// on the donut: the same order as enabledSlices, judged for the wheel as a
// whole (wheelAvailability) rather than for dropped files.
function previewSlices(catalog, wheel, choices, installed) {
  if (!wheel) return []
  var slices = []
  enabledIds(catalog, wheel, choices, installed).forEach(function(id) {
    var preset = catalog.presetById[id]
    var a = wheelAvailability(catalog, wheel, preset, installed)
    if (a.state !== "none") slices.push({ id: id, name: preset.name, target: preset.target, state: a.state, missing: a.missing })
  })
  return slices
}

// One face holds RING_SLICES. More than that is dealt over several faces,
// each ending in a "More" slice that turns to the next.
var MORE = "more"

function faceCount(total) {
  return total <= RING_SLICES ? 1 : Math.ceil(total / (RING_SLICES - 1))
}

// The page after `face`, wrapping round to the first.
function nextFace(face, faces) {
  return faces > 1 ? (face + 1) % faces : 0
}

// The page to show after something happens to the dial:
//   "turn"    More or the mouse wheel: the next page
//   "fewer"   conversions switched off: the same page if it still exists
//   anything else (opening, new files, another file type, the Formats
//   preview starting or ending): the first, full page
function faceAfter(event, face, faces) {
  if (event === "turn") return nextFace(face, faces)
  if (event === "fewer") return face < faces ? face : 0
  return 0
}

function faceSlices(slices, face) {
  var faces = faceCount(slices.length)
  if (faces === 1) return slices
  var size = RING_SLICES - 1
  var index = ((face % faces) + faces) % faces
  return slices.slice(index * size, index * size + size)
    .concat([{ id: MORE, name: "More", target: "", state: MORE, missing: [] }])
}

// ---------------------------------------------------------- geometry

// Angles are clockwise from 12 o'clock in radians; slice i is centred on i·span.
function span(count) {
  return count <= 0 ? 2 * Math.PI : 2 * Math.PI / count
}

function angleOf(cx, cy, x, y) {
  var a = Math.atan2(x - cx, cy - y)
  return a < 0 ? a + 2 * Math.PI : a
}

// { kind: "outside" | "center" | "ring" | "slice", index }
function hitTest(cx, cy, x, y, inner, outer, count, slack) {
  var d = Math.sqrt((x - cx) * (x - cx) + (y - cy) * (y - cy))
  if (d < inner) return { kind: "center", index: -1 }
  if (d > outer + (slack || 0)) return { kind: "outside", index: -1 }
  if (count <= 0) return { kind: "ring", index: -1 }
  var s = span(count)
  return { kind: "slice", index: Math.floor((angleOf(cx, cy, x, y) + s / 2) / s) % count }
}

// Point at a clockwise-from-top angle, for placing labels.
function pointAt(cx, cy, radius, angle) {
  return { x: cx + radius * Math.sin(angle), y: cy - radius * Math.cos(angle) }
}

// ---------------------------------------------------------- position

// Where the dial sits, kept as distances from the nearest corner of its
// monitor's usable area (inside the bar), so it stays in "its" corner on any
// screen:  { x: "left" | "right", dx, y: "top" | "bottom", dy }
// Distances are in logical pixels from that edge to the window's edge; the
// window may hang past the edge by its transparent shadow `margin`.
var MAX_OFFSET = 10000

// The usable area of a monitor from `hyprctl -j monitors`, in logical pixels.
function usableArea(monitor) {
  var r = Array.isArray(monitor.reserved) ? monitor.reserved : [0, 0, 0, 0]
  var scale = monitor.scale > 0 ? monitor.scale : 1
  var transposed = monitor.transform % 2 === 1
  var w = (transposed ? monitor.height : monitor.width) / scale
  var h = (transposed ? monitor.width : monitor.height) / scale
  return { left: monitor.x + r[0], top: monitor.y + r[1], right: monitor.x + w - r[2], bottom: monitor.y + h - r[3] }
}

// The placement of a window from `hyprctl -j clients` on its monitor, or null
// when less than half of it is on that monitor (dragged mostly off-screen:
// not a place to come back to).
function placementOf(client, monitor, margin) {
  if (!client || !monitor || !Array.isArray(client.at) || !Array.isArray(client.size)) return null
  var a = usableArea(monitor)
  var x = client.at[0], y = client.at[1], w = client.size[0], h = client.size[1]
  var visibleW = Math.min(x + w, a.right + margin) - Math.max(x, a.left - margin)
  var visibleH = Math.min(y + h, a.bottom + margin) - Math.max(y, a.top - margin)
  if (w <= 0 || h <= 0 || visibleW < w / 2 || visibleH < h / 2) return null
  var right = x + w / 2 > (a.left + a.right) / 2
  var bottom = y + h / 2 > (a.top + a.bottom) / 2
  return {
    x: right ? "right" : "left", dx: Math.round(right ? a.right - (x + w) : x - a.left),
    y: bottom ? "bottom" : "top", dy: Math.round(bottom ? a.bottom - (y + h) : y - a.top)
  }
}

// Whether a placement is the default spot (within a pixel): saving that
// would count as "moved" for no reason.
function isDefaultPlacement(p, margin, defaultGap) {
  return !!p && p.x === "right" && p.y === "top"
    && Math.abs(p.dx - (defaultGap - margin)) <= 1 && Math.abs(p.dy - (defaultGap - margin)) <= 1
}

// position.json, checked: a placement or null.
function parsePlacement(text) {
  var p
  try { p = JSON.parse(String(text || "")) } catch (e) { return null }
  if (!p || (p.x !== "left" && p.x !== "right") || (p.y !== "top" && p.y !== "bottom")) return null
  if (typeof p.dx !== "number" || typeof p.dy !== "number" || !isFinite(p.dx) || !isFinite(p.dy)) return null
  function bound(n) { return Math.max(-MAX_OFFSET, Math.min(MAX_OFFSET, Math.round(n))) }
  return { x: p.x, dx: bound(p.dx), y: p.y, dy: bound(p.dy) }
}

// Where a window of this size goes on a monitor: the placement (or the
// default, top-right under the bar), always pulled fully inside the usable
// area, give or take the shadow margin. Converter.qml's Hyprland rules do the
// same in Lua; this is the reference the tests pin down.
function pointFor(placement, area, w, h, margin, defaultGap) {
  var p = placement || { x: "right", dx: defaultGap - margin, y: "top", dy: defaultGap - margin }
  var x = p.x === "left" ? area.left + p.dx : area.right - p.dx - w
  var y = p.y === "top" ? area.top + p.dy : area.bottom - p.dy - h
  x = Math.max(area.left - margin, Math.min(x, area.right + margin - w))
  y = Math.max(area.top - margin, Math.min(y, area.bottom + margin - h))
  return { x: Math.floor(x), y: Math.floor(y) }
}

// The placement as a Lua table for `hyprctl eval`, or "nil" for the default.
// Only numbers and the two fixed words of each axis ever reach Lua.
function placementLua(placement) {
  var p = placement ? parsePlacement(JSON.stringify(placement)) : null
  if (!p) return "nil"
  return "{ x = '" + p.x + "', dx = " + p.dx + ", y = '" + p.y + "', dy = " + p.dy + " }"
}

// ---------------------------------------------------------- files

function basename(path) {
  var s = String(path || "").replace(/\/+$/, "")
  return s.slice(s.lastIndexOf("/") + 1)
}

function dirname(path) {
  var s = String(path || "")
  var i = s.lastIndexOf("/")
  return i <= 0 ? "/" : s.slice(0, i)
}

// A dropped file URL as a local path, or "" for anything that isn't a file on
// this machine: only file:///path and file://localhost/path. A URL naming
// another host (file://server/share/x) is refused rather than read as the
// same path here. The path is decoded and otherwise kept exactly.
function urlToPath(url) {
  var s = String(url || "")
  if (s.indexOf("file://") !== 0) return s.charAt(0) === "/" && s.indexOf("\u0000") < 0 ? s : ""
  var rest = s.slice(7)
  var slash = rest.indexOf("/")
  if (slash < 0) return ""
  var host = rest.slice(0, slash).toLowerCase()
  if (host !== "" && host !== "localhost") return ""
  var path
  try { path = decodeURIComponent(rest.slice(slash)) } catch (e) { return "" }
  return path.charAt(0) === "/" && path.indexOf("\u0000") < 0 ? path : ""
}

// "archive.tar.gz" should resolve to tar.gz before gz.
function formatForPath(path, extMap) {
  var name = basename(path).toLowerCase()
  var parts = name.split(".")
  for (var n = Math.min(3, parts.length - 1); n >= 1; n--) {
    var ext = parts.slice(parts.length - n).join(".")
    if (extMap && ext in extMap) return extMap[ext]
  }
  return ""
}

// The output of pick-files.py: one file URI per line. Every line must be a
// local file URI; otherwise the whole answer is refused (null), never guessed
// at, so a selection can't turn into other files than the ones picked.
function pickedPaths(text) {
  var lines = String(text || "").split("\n").filter(function(line) { return line !== "" })
  var paths = []
  for (var i = 0; i < lines.length; i++) {
    if (lines[i].indexOf("file://") !== 0) return null
    var path = urlToPath(lines[i])
    if (path === "") return null
    paths.push(path)
  }
  return paths
}

// Absolute, de-duplicated paths as file records. A path is kept exactly as
// given (a name may start or end with spaces); empty lines, relative paths and
// paths with NUL in them are dropped.
function toFiles(paths, extMap) {
  var seen = ({})
  var out = []
  paths.forEach(function(p) {
    var path = String(p === undefined || p === null ? "" : p)
    if (path.charAt(0) !== "/" || path.indexOf("\u0000") >= 0 || seen[path]) return
    seen[path] = true
    out.push({ path: path, name: basename(path), format: formatForPath(path, extMap) })
  })
  return out
}

// Filee's CLI expands any input containing * or ? as a wildcard and has no
// way to escape it, so such a path could convert other files in its folder.
// The format all these files share, or "" when they differ or one isn't
// known: what the middle of the dial names them by.
function commonFormat(files) {
  if (files.length === 0) return ""
  var first = files[0].format
  return files.every(function(f) { return f.format === first }) ? first : ""
}

// What check-files.py says about `files`: { ok, staged, stagingFailed,
// error, files, results, dir, folder, mode } where `error` is the key of why not,
// and each file gains `use`, the path the converter gets (the file itself,
// or a private copy of it). ok only when every file came back checked, in
// order, with a `use` that is the file or lies inside `staging`: all or
// nothing. With copies, `results` is where the converter writes (inside
// `staging`), `dir` the one folder the originals were chosen in (links
// resolved) and `folder` its [device, inode], and `mode` the permission
// bits all of them allow: results are placed there with no more than that.
function checkedFiles(files, text, staging) {
  var bad = { ok: false, staged: false, stagingFailed: false, error: "error.notFiles", files: [] }
  var data
  try { data = JSON.parse(String(text || "")) } catch (e) { return bad }
  if (data && data.stagingFailed === true)
    return { ok: false, staged: false, stagingFailed: true, error: "error.staging", files: [] }
  if (!data || !Array.isArray(data.files) || data.files.length !== files.length) return bad
  var out = []
  var mode = 438 // 0666
  for (var i = 0; i < files.length; i++) {
    var entry = data.files[i]
    if (!entry || entry.ok !== true || entry.path !== files[i].path || typeof entry.use !== "string") return bad
    if (entry.use !== files[i].path && entry.use.indexOf(staging + "/") !== 0) return bad
    if (!isFolderId(entry.folder) || typeof entry.mode !== "number" || entry.mode < 0) return bad
    if (typeof entry.dir !== "string" || entry.dir.charAt(0) !== "/") return bad
    mode &= entry.mode
    out.push({ path: files[i].path, name: files[i].name, format: files[i].format, use: entry.use,
               dir: entry.dir, folder: entry.folder })
  }
  var staged = data.staged === true
  if (!staged) return { ok: true, staged: false, stagingFailed: false, error: "", files: out, results: "", folder: null, mode: 0 }
  if (typeof data.results !== "string" || data.results.indexOf(staging + "/") !== 0) return bad
  // Results are converted into one folder, then placed in one: with
  // originals in several, some would land beside the wrong files. (The
  // folder each was chosen in, as check-files.py opened it.)
  if (out.some(function(f) {
    return f.dir !== out[0].dir || f.folder[0] !== out[0].folder[0] || f.folder[1] !== out[0].folder[1]
  }))
    return { ok: false, staged: false, stagingFailed: false, error: "error.oneFolder", files: [] }
  return { ok: true, staged: true, stagingFailed: false, error: "", files: out,
           results: data.results, dir: out[0].dir, folder: out[0].folder, mode: mode }
}

function isFolderId(folder) {
  return Array.isArray(folder) && folder.length === 2
    && folder.every(function(n) { return typeof n === "string" && /^[0-9]+$/.test(n) })
}

// The command that places a conversion's results (check-files.py --place):
// beside the files as chosen, in the folder `folder` identifies.
function placeArgs(checked) {
  return ["--place", checked.results, checked.dir,
          checked.folder[0], checked.folder[1], String(checked.mode)]
}

// `parsed` (parseResult) after its results were placed: a file whose
// results couldn't all be placed is failed, with `error` (and no outputs
// are reported from the staging folder). `text` is check-files.py --place's
// answer; unreadable, nothing counts as placed.
function placedResult(parsed, text, results, error) {
  var data
  try { data = JSON.parse(String(text || "")) } catch (e) { data = null }
  var placed = data && data.placed && typeof data.placed === "object" ? data.placed : ({})
  var prefix = results + "/"
  function placedPath(output) {
    if (output.indexOf(prefix) !== 0) return null
    var rest = output.slice(prefix.length)
    var slash = rest.indexOf("/")
    var top = prefix + (slash < 0 ? rest : rest.slice(0, slash))
    var to = placed[top]
    if (typeof to !== "string") return null
    return slash < 0 ? to : to + rest.slice(slash)
  }
  return {
    ok: parsed.ok,
    error: parsed.error,
    files: parsed.files.map(function(f) {
      if (f.state !== "done") return f
      var outputs = f.outputs.map(placedPath)
      if (outputs.some(function(o) { return o === null }))
        return { source: f.source, state: "failed", outputs: [], error: error, needs: [] }
      return { source: f.source, state: f.state, outputs: outputs, error: f.error, needs: f.needs }
    })
  }
}

function isLiteralPath(path) {
  return !/[*?]/.test(String(path || ""))
}

// `filee-cli convert` for these files: each given by `use` when it has one
// (a checked path or a private copy), else its path. `outputFolder`, when
// set, is where results go instead of next to the paths given: the run's
// private results folder, when copies are converted.
function convertArgs(files, presetId, outputFolder) {
  var args = ["convert"]
  files.forEach(function(f) {
    var path = f.use || f.path
    if (f.format !== "" && isLiteralPath(path)) args.push(path)
  })
  if (outputFolder) args.push("--output", outputFolder)
  args.push("--preset", presetId, "--json")
  return args
}

function cap(text) {
  var s = String(text || "")
  return s.length > MAX_TEXT ? s.slice(0, MAX_TEXT) + "…" : s
}

// One line of the engine's progress stream (stderr of `convert --json`):
// { kind: "progress", source, fraction } or { kind: "file", source }, else null.
function parseEvent(line) {
  var data
  try { data = JSON.parse(String(line || "")) } catch (e) { return null }
  if (!data || typeof data.source !== "string") return null
  if (data.event === "progress" && typeof data.fraction === "number")
    return { kind: "progress", source: data.source, fraction: Math.max(0, Math.min(1, data.fraction)) }
  if (data.event === "file") return { kind: "file", source: data.source }
  return null
}

// Overall fraction of a run of `total` files, from the per-file fractions
// seen so far ({ source: fraction }, 1 once a file is final).
function overallProgress(fractions, total) {
  if (total <= 0) return 0
  var sum = 0
  Object.keys(fractions).forEach(function(source) { sum += fractions[source] })
  return Math.max(0, Math.min(1, sum / total))
}

// Parses `filee-cli convert --json`; returns { ok, files[], error }.
function parseResult(text) {
  var data
  try { data = JSON.parse(String(text || "")) }
  catch (e) { return { ok: false, files: [], error: "Filee returned no result" } }
  if (!data || !Array.isArray(data.files)) return { ok: false, files: [], error: "Unexpected output from Filee" }
  var files = data.files.slice(0, 500).map(function(f) {
    var outputs = Array.isArray(f.outputs) ? f.outputs.filter(function(o) { return typeof o === "string" }) : []
    return {
      source: String(f.source || ""),
      state: String(f.state || ""),
      outputs: outputs,
      error: cap(f.error || f.notice || ""),
      needs: idList(f.needsEngines)
    }
  })
  return { ok: true, files: files, error: "" }
}

// One-line summary for the donut's centre after a run.
function summarize(result) {
  var done = result.files.filter(function(f) { return f.state === "done" })
  var failed = result.files.filter(function(f) { return f.state !== "done" && f.state !== "skipped" })
  var outputs = []
  done.forEach(function(f) { outputs = outputs.concat(f.outputs) })
  var first = failed.length > 0 ? failed[0] : null
  return {
    ok: failed.length === 0 && done.length > 0,
    done: done.length,
    failed: failed.length,
    outputs: outputs,
    error: first ? (first.error || first.state) : "",
    // Optional tools the first failure asked for; the caller words it.
    needs: first ? first.needs : [],
    failedSources: failed.map(function(f) { return f.source })
  }
}
