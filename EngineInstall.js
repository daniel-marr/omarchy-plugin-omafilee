.pragma library

// Pure logic for setting up the conversion engine: reading engine.lock.json,
// naming the folders, building each command and checking what it printed.
// Converter.qml runs the steps; nothing here touches the system, so
// tests/run can exercise it under Node.
//
// The engine is a build of Filee's command line made by this repository's
// release workflow. engine.lock.json, reviewed with the rest of the source,
// names the one archive each version of the plugin accepts: its URL, its
// exact size and its SHA-256. Nothing is run or unpacked before all three
// match.

// The only place an engine may come from.
var RELEASES = "https://github.com/daniel-marr/omarchy-plugin-omafilee/releases/download/"
var MAX_ARCHIVE_BYTES = 300 * 1024 * 1024
var MAX_ENTRIES = 2000

var ENGINE_ID = /^[0-9A-Za-z][0-9A-Za-z._-]{0,31}$/
var SHA256 = /^[0-9a-f]{64}$/

// `uname -m` names to the architectures of engine.lock.json.
function archOf(machine) {
  var m = String(machine || "").trim()
  return m === "x86_64" ? "x64" : m === "aarch64" ? "arm64" : ""
}

// { ok, error, id, url, size, sha256, top } for this machine's architecture.
// `error` is a key of i18n/en.json, as are the results of `verify` and `describe`.
function parseLock(text, arch) {
  function bad(error) { return { ok: false, error: error, id: "", url: "", size: 0, sha256: "", top: "" } }
  var data
  try { data = JSON.parse(String(text || "")) } catch (e) { return bad("setup.error.lock") }
  if (!data || typeof data.id !== "string" || !ENGINE_ID.test(data.id) || !data.archives || typeof data.archives !== "object")
    return bad("setup.error.lock")
  var entry = arch ? data.archives[arch] : null
  if (!entry) return bad("setup.error.processor")
  if (typeof entry.url !== "string" || entry.url.indexOf(RELEASES) !== 0 || /[\s?#\\]|\.\./.test(entry.url))
    return bad("setup.error.lock")
  if (typeof entry.sha256 !== "string" || !SHA256.test(entry.sha256)) return bad("setup.error.lock")
  if (typeof entry.size !== "number" || entry.size % 1 !== 0 || entry.size <= 0 || entry.size > MAX_ARCHIVE_BYTES)
    return bad("setup.error.lock")
  return { ok: true, error: "", id: data.id, url: entry.url, size: entry.size, sha256: entry.sha256, top: "omafilee-engine-" + data.id }
}

// Where things live. `dataHome` is XDG_DATA_HOME or ~/.local/share. The
// engine folder carries the start of the archive's SHA-256, so a folder from
// any other archive is never mistaken for this one.
function paths(dataHome, lock) {
  var root = String(dataHome).replace(/\/+$/, "") + "/omafilee"
  var name = "engine-" + lock.id + "-" + lock.sha256.slice(0, 12)
  return {
    root: root,
    name: name,
    engine: root + "/" + name,
    executable: root + "/" + name + "/filee-cli",
    catalog: root + "/" + name + "/catalog.json",
    archive: root + "/" + name + ".download",
    staging: root + "/" + name + ".staging"
  }
}

// The steps of a set-up, in order. Each is one command, given as an argument
// list. `check` names the test its output must pass (see `verify`).
function steps(lock, p) {
  return [
    { name: "prepare", argv: ["mkdir", "-p", "--", p.root] },
    { name: "clean", argv: ["rm", "-rf", "--", p.staging, p.archive] },
    { name: "download", argv: ["curl", "--fail", "--silent", "--show-error", "--location", "--proto", "=https", "--proto-redir", "=https",
        "--max-filesize", String(lock.size), "--connect-timeout", "20", "--speed-limit", "1024", "--speed-time", "60",
        "--output", p.archive, "--", lock.url] },
    { name: "size", argv: ["stat", "--format=%s", "--", p.archive], check: "size" },
    { name: "checksum", argv: ["sha256sum", "--", p.archive], check: "sha256" },
    { name: "inspect", argv: ["tar", "--zstd", "-tvf", p.archive], check: "listing" },
    { name: "stage", argv: ["mkdir", "--", p.staging] },
    { name: "unpack", argv: ["tar", "--zstd", "-xf", p.archive, "-C", p.staging, "--no-same-owner"] },
    { name: "discard", argv: ["rm", "-rf", "--", p.engine] },
    { name: "activate", argv: ["mv", "--no-target-directory", "--", p.staging + "/" + lock.top, p.engine] },
    { name: "tidy", argv: ["rm", "-rf", "--", p.staging, p.archive] },
    // Engines of earlier versions: only this plugin's own folders, one level down.
    { name: "retire", argv: ["find", p.root, "-mindepth", "1", "-maxdepth", "1", "-type", "d", "-name", "engine-*", "!", "-name", p.name,
        "-exec", "rm", "-rf", "--", "{}", "+"] }
  ]
}

// "" when a step's output is acceptable, else the key of why not.
function verify(step, lock, stdout) {
  var out = String(stdout || "")
  if (step.check === "size")
    return out.trim() === String(lock.size) ? "" : "setup.error.size"
  if (step.check === "sha256")
    return out.slice(0, 64) === lock.sha256 && /^\s/.test(out.charAt(64)) ? "" : "setup.error.checksum"
  if (step.check === "listing") return checkListing(out, lock.top)
  return ""
}

// `tar -tv` of the archive: plain files and folders only, all inside the one
// expected top folder.
function checkListing(text, top) {
  var lines = String(text || "").split("\n").filter(function(l) { return l !== "" })
  if (lines.length === 0 || lines.length > MAX_ENTRIES) return "setup.error.contents"
  for (var i = 0; i < lines.length; i++) {
    var line = lines[i]
    var type = line.charAt(0)
    // mode owner/group size date time name
    var match = line.match(/^\S+\s+\S+\s+\d+\s+\S+\s+\S+\s(.+)$/)
    if ((type !== "-" && type !== "d") || !match) return "setup.error.contents"
    var name = match[1].replace(/\/+$/, "")
    if (name !== top && name.indexOf(top + "/") !== 0) return "setup.error.contents"
    if (name.split("/").indexOf("..") >= 0) return "setup.error.contents"
  }
  return ""
}

// The key of what to say while a step runs.
function describe(step) {
  return step.name === "download" ? "setup.downloading"
    : step.name === "size" || step.name === "checksum" || step.name === "inspect" ? "setup.checking"
    : step.name === "prepare" || step.name === "clean" ? "setup.starting"
    : "setup.unpacking"
}

// The key of why a step that exited with an error failed.
function failure(step) {
  return step.name === "download" ? "setup.error.download" : "setup.error.step"
}

function megabytes(bytes) {
  return Math.max(1, Math.round(bytes / (1024 * 1024)))
}
