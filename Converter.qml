import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Hyprland
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "FileeModel.js" as Model
import "EngineInstall.js" as Install

// Filee's donut, drawn in the Omarchy theme. Drop files on the middle and the
// conversions for that file type fan out around it; click one to convert. Or
// drop straight onto a slice to convert in one go, as in Filee itself.
//
// Conversions are done by the engine: a build of Filee's command line that
// the plugin sets up itself, once, when the user asks (see EngineInstall.js).
// The engine carries a catalogue of everything it can do, so the wheel is
// drawn without starting it; it runs only to convert.
//
// A real (xdg-toplevel) window titled "OmaFilee Dial", so Hyprland moves it with
// its own Super+drag. The plugin registers its own Hyprland rules at runtime
// (see hyprLua): float and pin the window, place it top-right under the bar
// each time it opens, and raise it above other windows. It closes only from
// the bar button (or `omarchy-shell shell hide daniel-marr.omafilee`).
Item {
  id: root

  property var shell: null
  property var manifest: null
  property bool opened: false
  property bool formatsOpen: false
  property bool formatsPending: false

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  // ------------------------------------------------------------ engine state

  readonly property string home: Quickshell.env("HOME") || ""
  readonly property string dataHome: Quickshell.env("XDG_DATA_HOME") || (home + "/.local/share")
  // The plugin's own folder: the user's format switches, and Filee's
  // settings and logs (kept apart from a Filee the user installed themselves).
  readonly property string settingsDir: (Quickshell.env("XDG_CONFIG_HOME") || (home + "/.config")) + "/omafilee"

  property string machine: ""
  property string lockText: ""
  readonly property var lock: machine !== "" && lockText !== "" ? Install.parseLock(lockText, Install.archOf(machine)) : null
  readonly property var enginePaths: lock && lock.ok ? Install.paths(dataHome, lock) : null

  // "starting"  reading the lock and looking for the engine
  // "blocked"   no engine can be set up here (lock.error says why)
  // "missing"   not set up yet, or set-up failed (setupError says why)
  // "setup"     set-up running
  // "ready"     catalogue loaded
  property string engineState: "starting"
  property var catalog: null
  property var installedTools: []
  // Defaults depend on the tools, so switches wait until they are known.
  property bool toolsKnown: false
  property var choices: ({})

  property var setupSteps: []
  property int setupIndex: -1
  // A key of i18n/en.json: why the last set-up did not finish.
  property string setupError: ""
  property bool setupCancelled: false
  property real downloaded: 0
  readonly property var setupStep: setupIndex >= 0 && setupIndex < setupSteps.length ? setupSteps[setupIndex] : null

  // ------------------------------------------------------------ donut state

  property var files: []
  property var dragFiles: []
  property bool dragActive: false
  property var hover: ({ kind: "outside", index: -1 })

  property bool busy: false
  property var activeSlice: null
  property var result: null
  property var pendingRequest: null
  // Per-file fractions of the running conversion, and what they add up to.
  property var fractions: ({})
  property int converting: 0
  property real progress: 0
  property string lastErrorLine: ""

  readonly property real outerRadius: Style.space(150)
  readonly property real innerRadius: outerRadius * 0.42
  readonly property real popOut: Style.space(7)
  readonly property real shadowMargin: Style.space(16)
  readonly property real side: 2 * (outerRadius + popOut + shadowMargin)

  readonly property color fg: Commons.Color.popups.text
  // Opaque: the theme's popup background can carry alpha.
  readonly property color bg: Qt.rgba(Commons.Color.popups.background.r, Commons.Color.popups.background.g, Commons.Color.popups.background.b, 1)
  readonly property color border: Commons.Color.popups.border
  readonly property color accent: Commons.Color.accent
  readonly property string fontFamily: Style.font.family

  readonly property bool ready: engineState === "ready" && catalog !== null
  readonly property var shownFiles: dragActive && dragFiles.length > 0 ? dragFiles : files
  // The wheel of the files on the donut.
  readonly property var filesWheel: ready && shownFiles.length > 0 ? Model.selectWheel(catalog.wheels, shownFiles) : null
  // While Formats is open the donut previews the file type selected there,
  // so every switch shows on the ring as it is thrown.
  readonly property var previewWheel: formatsOpen && ready && formatsWindow.wheel ? formatsWindow.wheel : null
  readonly property bool previewing: previewWheel !== null
  readonly property var wheel: previewing ? previewWheel : filesWheel
  readonly property string wheelId: wheel ? wheel.id : ""
  // Every switched-on conversion that fits; `slices` is the face showing.
  readonly property var allSlices: !wheel ? []
    : previewing ? Model.previewSlices(catalog, wheel, choices, installedTools)
    : Model.enabledSlices(catalog, wheel, choices, shownFiles, installedTools)
  readonly property int faces: Model.faceCount(allSlices.length)
  property int face: 0
  readonly property var slices: Model.faceSlices(allSlices, face)
  readonly property int hoverIndex: hover.kind === "slice" && !busy ? hover.index : -1
  readonly property var hoverSlice: hoverIndex >= 0 && hoverIndex < slices.length ? slices[hoverIndex] : null
  // The dial always starts on its first, full page: for another file type,
  // new files, the preview starting or ending, and each opening. Only More
  // and the mouse wheel turn it.
  // (FileeModel.faceAfter holds the rules, with tests.)
  onWheelIdChanged: face = Model.faceAfter("wheel", face, faces)
  onPreviewingChanged: face = Model.faceAfter("preview", face, faces)
  onFilesChanged: if (!holdFace) face = Model.faceAfter("files", face, faces)
  onFacesChanged: face = Model.faceAfter("fewer", face, faces)
  // Set while files dropped on More are loaded, so More turns from the page
  // they were dropped on rather than from the first.
  property bool holdFace: false

  readonly property var icons: ({
    drop: String.fromCodePoint(0xF0552),
    file: String.fromCodePoint(0xF0214),
    files: String.fromCodePoint(0xF0222),
    done: String.fromCodePoint(0xF012C),
    failed: String.fromCodePoint(0xF0026),
    setup: String.fromCodePoint(0xF01DA),
    preview: String.fromCodePoint(0xF0756)
  })

  // ------------------------------------------------------------ lifecycle

  // Payload (all optional):
  //   {"files": ["/abs/path", ...], "preset": "to-webp", "convert": true}
  // loads files, and converts with the preset when asked.
  //   {"formats": true}
  // opens the format switches; {"formats": "toggle"} opens or closes them.
  //   {"setup": true}
  // starts set-up when the engine isn't there yet, as a click on "Set up" does.
  //   {"cancel": true}
  // cancels the conversion running, as a click on the middle does.
  //   {"pick": true}
  // opens the file picker, as a click on the empty middle does.
  //   {"position": "reset"}
  // puts the dial back in its default spot, top-right under the bar.
  function open(payloadJson) {
    var wasShown = root.opened && !root.closing
    root.closing = false
    root.opened = true
    if (!wasShown) root.appear()
    root.refreshTools()
    var payload = ({})
    try { payload = JSON.parse(payloadJson || "{}") || ({}) } catch (e) { payload = ({}) }
    // Asked for before the catalogue has loaded: opened once it has.
    if (payload.formats === true || payload.formats === "toggle") {
      if (!root.ready) root.formatsPending = true
      else root.formatsOpen = payload.formats === true || !root.formatsOpen
    }
    if (payload.setup === true && root.engineState === "missing") root.startSetup()
    if (payload.position === "reset") root.resetPosition()
    if (payload.pick === true) root.pick()
    if (payload.cancel === true && root.busy) root.cancel()
    if (Array.isArray(payload.files))
      root.loadFiles(payload.files.slice(0, 200).filter(function(p) { return typeof p === "string" }))
    if (typeof payload.preset === "string" && /^[A-Za-z0-9._-]{1,48}$/.test(payload.preset)) {
      root.pendingRequest = { preset: payload.preset, convert: payload.convert === true }
      root.applyPendingRequest()
    }
  }

  // The dial stays up while Hyprland says where it is, so the next opening
  // can put it back there.
  function close() {
    root.formatsOpen = false
    root.hover = { kind: "outside", index: -1 }
    if (!root.opened || root.closing) return
    root.closing = true
    root.positionPending = true
    clientsProc.begin()
    monitorsProc.begin()
    appearAnim.stop()
    vanishAnim.start()
  }

  // ------------------------------------------------------------ motion

  // The dial fades in growing from the middle, and shrinks and fades away:
  // its own animation, since Hyprland's is turned off for it (see hyprLua).
  readonly property real shrunk: 0.6
  property bool positionPending: false

  // Every appearance starts on the first page, also one that interrupts a
  // closing (which never set `opened` false).
  function appear() {
    root.face = Model.faceAfter("open", root.face, root.faces)
    vanishAnim.stop()
    donut.scale = root.shrunk
    donut.opacity = 0
    appearAnim.restart()
  }

  ParallelAnimation {
    id: appearAnim
    NumberAnimation { target: donut; property: "scale"; to: 1; duration: Style.duration(200); easing.type: Easing.Bezier; easing.bezierCurve: Style.easeOut }
    NumberAnimation { target: donut; property: "opacity"; to: 1; duration: Style.duration(160); easing.type: Easing.OutCubic }
  }

  ParallelAnimation {
    id: vanishAnim
    NumberAnimation { target: donut; property: "scale"; to: root.shrunk; duration: Style.duration(160); easing.type: Easing.InCubic }
    NumberAnimation { target: donut; property: "opacity"; to: 0; duration: Style.duration(160); easing.type: Easing.InCubic }
    onFinished: root.finishClose()
  }

  function applyPendingRequest() {
    var req = root.pendingRequest
    if (!req || !root.ready) return
    root.pendingRequest = null
    var preset = root.catalog.presetById[req.preset]
    if (!preset) { root.showError(strings.t("error.unknownPreset").arg(req.preset)); return }
    if (req.convert) root.convert(preset)
  }

  // ------------------------------------------------------------ files

  function loadFiles(paths) {
    root.files = Model.toFiles(paths, root.ready ? root.catalog.extMap : ({}))
    root.result = null
  }

  function clearFiles() {
    root.files = []
    root.result = null
  }

  // A cancel is not a failure: the files stay loaded and the middle says so.
  function showCancelled() {
    root.result = { ok: false, cancelled: true, done: 0, failed: 0, outputs: [], error: "", needs: [], failedSources: [] }
  }

  function showError(message) {
    root.result = { ok: false, done: 0, failed: 0, outputs: [], error: Model.cap(message), needs: [], failedSources: [] }
  }

  // ------------------------------------------------------------ set-up

  // The catalogue inside the engine folder is the sign that set-up finished:
  // the folder is moved into place whole, after every check has passed.
  function catalogLoaded(text) {
    var parsed = Model.parseCatalog(text)
    if (!parsed.ok) {
      root.catalog = null
      root.setupError = "setup.error.catalog"
      root.engineState = "missing"
      return
    }
    root.catalog = parsed
    root.setupError = ""
    root.engineState = "ready"
    if (root.formatsPending && root.opened) root.formatsOpen = true
    root.formatsPending = false
    root.refreshTools()
    // Files that arrived before the catalogue had no extension map yet.
    if (root.files.length > 0) root.loadFiles(root.files.map(function(f) { return f.path }))
    root.applyPendingRequest()
  }

  function startSetup() {
    if (root.setupIndex >= 0 || !root.enginePaths || root.engineState !== "missing") return
    root.setupError = ""
    root.setupCancelled = false
    root.downloaded = 0
    root.setupSteps = Install.steps(root.lock, root.enginePaths)
    root.engineState = "setup"
    root.setupIndex = 0
    root.runSetupStep()
  }

  function runSetupStep() {
    setupProc.command = root.setupStep.argv
    setupProc.begin()
  }

  function setupStepExited(exitCode, stdoutText, stderrText) {
    var step = root.setupStep
    if (!step) return
    var why = root.setupCancelled ? "cancelled"
      : exitCode !== 0 ? Install.failure(step)
      : Install.verify(step, root.lock, stdoutText)
    if (why !== "") {
      if (exitCode !== 0 && !root.setupCancelled)
        console.warn("omafilee: set-up step", step.name, "exited with", exitCode, Model.cap(String(stderrText || "").trim()))
      root.endSetup(root.setupCancelled ? "" : why)
      return
    }
    if (root.setupIndex + 1 < root.setupSteps.length) {
      root.setupIndex += 1
      root.runSetupStep()
      return
    }
    root.setupIndex = -1
    root.setupSteps = []
    root.setupError = "setup.error.catalog"
    root.engineState = "starting"
    catalogFile.reload()
  }

  // Stopped early: leave nothing half-made behind, and keep any engine that
  // was already in place.
  // "Set up" is offered again only once the partial files are gone, so a
  // quick retry can't have its own download deleted under it.
  function endSetup(errorKey) {
    root.setupIndex = -1
    root.setupSteps = []
    root.cleanupError = errorKey
    cleanupProc.command = ["rm", "-rf", "--", root.enginePaths.staging, root.enginePaths.archive]
    cleanupProc.running = true
  }

  property string cleanupError: ""

  Process {
    id: cleanupProc
    onExited: {
      root.setupError = root.cleanupError
      root.engineState = "missing"
      catalogFile.reload()
    }
  }

  function cancelSetup() {
    if (root.setupIndex < 0) return
    root.setupCancelled = true
    if (setupProc.running) setupProc.signal(15)
  }

  // ------------------------------------------------------------ engine

  readonly property var engineEnvironment: ({ "FILEE_DATA_DIR": root.settingsDir + "/filee" })

  // Which optional tools (FFmpeg, LibreOffice, ...) the engine can use now.
  function refreshTools() {
    if (!root.ready || toolsProc.running) return
    toolsProc.command = [root.enginePaths.executable, "engines", "--json"]
    toolsProc.running = true
  }

  function convert(slice) {
    // Not while a cancel is still finishing: its fallback belongs to the old run.
    if (root.busy || stopProc.running || !slice || !root.ready) return
    var wildcard = root.files.find(function(f) { return !Model.isLiteralPath(f.path) })
    if (wildcard) {
      root.showError(strings.t("error.rename"))
      return
    }
    var usable = root.files.filter(function(f) { return f.format !== "" })
    if (usable.length === 0) {
      root.showError(strings.t(root.files.length === 0 ? "error.noFiles" : "error.unknownFiles"))
      return
    }
    root.result = null
    root.activeSlice = slice
    root.fractions = ({})
    root.progress = 0
    root.lastErrorLine = ""
    root.cancelling = false
    root.busy = true
    // First make sure every one is a file the user chose, and stays it:
    // check-files.py refuses folders, and copies a file that others could
    // swap (it sits in a folder they can write to) into a private folder.
    root.checking = usable
    root.staging = root.stagingRoot + "/" + Date.now()
    checkProc.command = ["python3", "-I", root.scriptPath("check-files.py"), root.staging]
      .concat(usable.map(function(f) { return f.path }))
    checkProc.begin()
  }

  property var checking: []
  // This run's private copies, if any; removed when it ends.
  readonly property string stagingRoot: (Quickshell.env("XDG_CACHE_HOME") || (root.home + "/.cache")) + "/omafilee/staging"
  property string staging: ""
  property var usedFor: ({})
  // With copies: what check-files.py answered, until their results are saved.
  property var placing: null

  function scriptPath(name) {
    return String(Qt.resolvedUrl(name)).replace(/^file:\/\//, "")
  }

  function clearStaging() {
    if (root.staging.indexOf(root.stagingRoot + "/") === 0)
      Quickshell.execDetached(["rm", "-rf", "--", root.staging])
    root.staging = ""
  }
  property bool cancelling: false
  property bool checkTimedOut: false

  // The file check stats every input and may copy some; on a stalled
  // network mount it could hang, so it gets a limit.
  Timer {
    interval: 300000
    running: checkProc.running
    onTriggered: {
      root.checkTimedOut = true
      checkProc.signal(15)
    }
  }

  // All or nothing: a folder, or a file that can't be read, stops the whole
  // conversion with every file still loaded. Converting the rest would report
  // success for a merged PDF that silently lacks one of its inputs.
  function filesChecked(text) {
    var checked = Model.checkedFiles(root.checking, text, root.staging)
    root.checking = []
    if (root.cancelling || !checked.ok) {
      root.busy = false
      root.clearStaging()
      if (root.cancelling) root.showCancelled()
      else root.showError(strings.t(root.checkTimedOut ? "error.checkTimeout" : checked.error))
      root.checkTimedOut = false
      return
    }
    var files = checked.files
    if (!checked.staged) root.clearStaging()
    root.placing = checked.staged ? checked : null
    var map = ({})
    files.forEach(function(f) { map[f.use] = f.path })
    root.usedFor = map
    root.converting = files.length
    // In a session of its own, so cancelling can stop the helpers the
    // converter starts (FFmpeg, LibreOffice...) along with it. SIGINT is
    // Filee's clean cancel; the shell ignores it, and a child inherits that,
    // so it is turned back on for the converter.
    // Copies are converted into a private folder; check-files.py --place
    // then saves the results in the originals' folder (checkedFiles allows
    // copies only when there is one), never the converter itself.
    // With check-files.py's umask: a result is never more readable than the
    // file it came from.
    convertProc.command = ["sh", "-c", 'umask "$1" && shift && exec "$@"', "omafilee-convert", checked.umask,
                           "env", "--default-signal=INT", "setsid", "--wait", root.enginePaths.executable]
      .concat(Model.convertArgs(files, root.activeSlice.id, checked.staged ? checked.results : ""))
    convertProc.begin()
  }

  // Stops the conversion and every program it started. The converter is
  // asked first (SIGINT is Filee's own cancel: it stops its helpers and
  // removes what they had half written); after up to five seconds, anything
  // still running in its session is stopped too. The session is used only
  // once it is known to be the converter's own, never the shell's; if it
  // can't be told apart, only the converter is stopped.
  function cancel() {
    root.cancelling = true
    if (checkProc.running) checkProc.signal(15)
    if (!convertProc.running || stopProc.running) return
    root.stoppingPid = convertProc.processId
    stopProc.command = ["sh", "-c", root.stopScript, "omafilee-stop", String(root.stoppingPid)]
    stopProc.running = true
  }

  // The converter a cancel is aimed at: its fallback signal goes to that
  // process only, never to a conversion started after it.
  property int stoppingPid: 0

  readonly property string stopScript: [
    "p=$1",
    "sid() { ps -o sid= -p \"$1\" 2>/dev/null | tr -d ' '; }",
    "me=$(sid \"$PPID\")",
    "s=$(sid \"$p\")",
    // setsid --wait forks when it can't make its own session: then it is the
    // child that leads the converter's session.
    "if [ \"$s\" = \"$me\" ]; then p=$(pgrep -P \"$p\" | head -n 1); s=$(sid \"$p\"); fi",
    "[ -n \"$s\" ] && [ \"$s\" != \"$me\" ] && [ \"$s\" = \"$p\" ] || exit 1",
    "kill -INT \"$p\" 2>/dev/null",
    "i=0; while kill -0 \"$p\" 2>/dev/null && [ $i -lt 50 ]; do sleep 0.1; i=$((i + 1)); done",
    "pkill -TERM -s \"$s\" 2>/dev/null",
    "exit 0"
  ].join("\n")

  Process {
    id: stopProc
    onExited: function(code) {
      if (code !== 0 && convertProc.running && convertProc.processId === root.stoppingPid) convertProc.signal(15)
      root.stoppingPid = 0
    }
  }

  // A line of the engine's stderr: a progress event, or the words of an error.
  function convertLine(line) {
    var event = Model.parseEvent(line)
    if (!event) {
      if (String(line || "").trim() !== "") root.lastErrorLine = Model.cap(String(line).trim())
      return
    }
    var next = ({})
    Object.keys(root.fractions).forEach(function(source) { next[source] = root.fractions[source] })
    next[event.source] = event.kind === "file" ? 1 : event.fraction
    root.fractions = next
    root.progress = Model.overallProgress(next, root.converting)
  }

  function finishConvert(exitCode, stdoutText) {
    if (root.placing && !root.cancelling && Model.parseResult(stdoutText).ok) {
      // Save the results where the originals are, then report.
      root.convertedText = stdoutText
      root.convertedExit = exitCode
      resultsProc.command = ["python3", "-I", root.scriptPath("check-files.py"), "--place",
                             root.placing.results, Model.dirname(root.placing.files[0].path)]
      resultsProc.begin()
      return
    }
    root.reportConvert(exitCode, stdoutText, "")
  }

  property string convertedText: ""
  property int convertedExit: 0

  // Saving is not stopped by a cancel: the conversion is over.
  function resultsSaved(placeText) {
    root.cancelling = false
    var text = root.convertedText
    root.convertedText = ""
    root.reportConvert(root.convertedExit, text, placeText)
  }

  function reportConvert(exitCode, stdoutText, placeText) {
    var placing = root.placing
    root.placing = null
    root.busy = false
    root.clearStaging()
    if (root.cancelling) {
      root.cancelling = false
      root.showCancelled()
      return
    }
    var parsed = Model.parseResult(stdoutText)
    if (!parsed.ok) {
      root.showError(root.lastErrorLine !== "" ? root.lastErrorLine
        : exitCode === 0 ? strings.t("error.noResult") : strings.t("error.exit").arg(exitCode))
      return
    }
    if (placing) parsed = Model.placedResult(parsed, placeText, placing.results, strings.t("error.place"))
    var summary = Model.summarize(parsed)
    // Copies report their own paths: name the originals the user chose.
    summary.failedSources = summary.failedSources.map(function(source) { return root.usedFor[source] || source })
    root.usedFor = ({})
    root.result = summary
    // Keep failed files loaded so another slice can be tried.
    root.files = root.files.filter(function(f) { return summary.failedSources.indexOf(f.path) >= 0 })
  }

  // A finished conversion shows "Done" for a few seconds, then the dial says
  // it is ready for the next files (it already is: a click on the middle
  // picks). A failure stays, with its files still loaded, until the user does
  // something.
  Timer {
    interval: 4000
    running: root.result !== null && root.result.ok && !root.busy && !root.dragActive && root.files.length === 0
    onTriggered: root.result = null
  }

  // ------------------------------------------------------------ switches

  function setChoice(wheel, presetId, enabled) {
    if (!root.toolsKnown) return
    root.choices = Model.withChoice(wheel, root.choices, presetId, enabled, Model.defaultIds(root.catalog, wheel, root.installedTools))
    root.saveChoices()
  }

  // While Formats is open, look for newly installed tools now and then, so
  // their conversions move up into the active list without reopening it.
  Timer {
    interval: 5000
    repeat: true
    running: root.formatsOpen && root.ready
    onTriggered: root.refreshTools()
  }

  // The list was dragged into a new order: the ring follows it.
  function setOrder(wheel, presetIds) {
    if (!root.toolsKnown) return
    root.choices = Model.withOrder(wheel, root.choices, presetIds, Model.defaultOrder(root.catalog, wheel, root.installedTools))
    root.saveChoices()
  }

  function resetChoices(wheelId) {
    root.choices = Model.withoutWheel(root.choices, wheelId)
    root.saveChoices()
  }

  function saveChoices() {
    choicesFile.setText(JSON.stringify(root.choices, null, 2) + "\n")
  }

  // ------------------------------------------------------------ input

  function hitAt(x, y) {
    return Model.hitTest(root.side / 2, root.side / 2, x, y, root.innerRadius, root.outerRadius, root.slices.length, root.popOut)
  }

  function turnFace() {
    root.face = Model.faceAfter("turn", root.face, root.faces)
  }

  function pick() {
    if (root.ready && pickProc.waiting === 0) pickProc.begin()
  }

  function clicked(hit, button) {
    if (hit.kind === "center") {
      if (root.engineState === "setup") { root.cancelSetup(); return }
      if (root.engineState === "missing") { root.startSetup(); return }
      if (!root.ready) return
      if (button === Qt.RightButton) { root.clearFiles(); return }
      if (root.busy) root.cancel()
      else if (root.previewing) return
      // With files loaded the middle clears them; otherwise it always picks,
      // "Done" showing or not.
      else if (root.files.length > 0) root.clearFiles()
      else root.pick()
      return
    }
    if (!root.ready || root.busy || button !== Qt.LeftButton) return
    if (root.previewing) {
      if (hit.kind === "slice" && root.slices[hit.index].state === Model.MORE) root.turnFace()
      return
    }
    if (hit.kind === "slice" && root.files.length > 0) root.sliceChosen(root.slices[hit.index])
    else if ((hit.kind === "ring" || hit.kind === "slice") && root.files.length === 0) root.pick()
  }

  function sliceChosen(slice) {
    if (!slice) return
    if (slice.state === Model.MORE) root.turnFace()
    else if (slice.state === "needs") root.showError(strings.t("center.needs").arg(Model.toolNames(slice.missing)))
    else root.convert(slice)
  }

  function megabytes(bytes) {
    return Commons.I18n.formatNumber(Install.megabytes(bytes), 0)
  }

  readonly property string centerTitle: {
    if (root.engineState === "starting") return strings.t("center.name")
    if (root.engineState === "blocked") return strings.t("center.unavailable")
    if (root.engineState === "setup") return strings.t(root.setupStep ? Install.describe(root.setupStep) : "setup.starting")
    if (root.engineState === "missing") return strings.t(root.setupError !== "" ? "setup.failed" : "setup.title")
    if (root.busy) return strings.t("center.converting")
    if (root.previewing) return root.hoverSlice ? root.sliceTitle(root.hoverSlice) : root.wheel.name
    if (root.dragActive) return root.hoverSlice ? root.sliceTitle(root.hoverSlice)
      : root.hover.kind === "center" ? strings.t("center.drop")
      : root.filesTitle(root.dragFiles)
    if (root.hoverSlice && root.files.length > 0) return root.sliceTitle(root.hoverSlice)
    if (root.result && root.result.cancelled) return strings.t("center.cancelled")
    if (root.result) return root.result.ok ? strings.t("center.done")
      : root.result.done > 0 ? strings.tn("center.failedCount", root.result.failed).arg(Commons.I18n.formatNumber(root.result.failed, 0))
      : strings.t("center.failed")
    if (root.files.length > 0) return root.filesTitle(root.files)
    return strings.t("center.name")
  }

  readonly property string centerSubtitle: {
    if (root.engineState === "starting") return strings.t("center.starting")
    if (root.engineState === "blocked") return strings.t(root.lock ? root.lock.error : "setup.error.lock")
    if (root.engineState === "setup")
      return root.setupStep && root.setupStep.name === "download" && root.downloaded > 0
        ? strings.t("setup.progress").arg(root.megabytes(root.downloaded)).arg(root.megabytes(root.lock.size))
        : strings.t("setup.cancel")
    if (root.engineState === "missing")
      return root.setupError !== "" ? strings.t("setup.retry").arg(strings.t(root.setupError))
        : strings.t("setup.offer").arg(root.megabytes(root.lock.size))
    if (root.busy) return root.activeSlice ? strings.t("center.converting.cancel").arg(root.activeSlice.name) : strings.t("setup.cancel")
    if (root.previewing) {
      if (root.hoverSlice && root.hoverSlice.state === Model.MORE) return strings.t("center.more")
      if (root.hoverSlice && root.hoverSlice.state === "needs") return strings.t("center.needs").arg(Model.toolNames(root.hoverSlice.missing))
      return ""
    }
    if (root.hoverSlice && (root.dragActive || root.files.length > 0)) {
      if (root.hoverSlice.state === Model.MORE) return strings.t("center.more")
      if (root.hoverSlice.state === "needs") return strings.t("center.needs").arg(Model.toolNames(root.hoverSlice.missing))
      return strings.t(root.dragActive ? "center.drop.convert" : "center.click.convert")
    }
    if (root.dragActive) return strings.t("center.drop.pick")
    if (root.result && !root.result.ok)
      return root.result.needs.length > 0 ? strings.t("center.needs").arg(Model.toolNames(root.result.needs)) : root.result.error
    if (root.result) return strings.tn("center.saved", root.result.done).arg(Commons.I18n.formatNumber(root.result.done, 0))
    if (root.files.length > 0) return strings.t("center.pick")
    return strings.t("center.idle")
  }

  function sliceTitle(slice) {
    return slice.state === Model.MORE ? strings.t("slice.more") : slice.name
  }

  // Loaded files by their type, not their names: "PDF", "PNG × 3"; files of
  // different types are counted, and one of an unknown type is "File".
  function filesTitle(list) {
    var format = root.ready ? Model.commonFormat(list) : ""
    var name = format !== "" && root.catalog.formats[format] ? root.catalog.formats[format].name : ""
    if (name === "") return list.length === 1 ? strings.t("center.file") : root.fileCount(list.length)
    return list.length === 1 ? name : strings.t("center.sameFiles").arg(name).arg(Commons.I18n.formatNumber(list.length, 0))
  }

  function fileCount(count) {
    return strings.tn("center.files", count).arg(Commons.I18n.formatNumber(count, 0))
  }

  readonly property bool showsResult: root.ready && root.result !== null && !root.busy && !root.dragActive
  readonly property bool failed: (root.showsResult && !root.result.ok) || root.engineState === "blocked"
    || (root.engineState === "missing" && root.setupError !== "")

  readonly property string centerIcon: !root.ready ? (root.failed ? root.icons.failed : root.icons.setup)
    : root.previewing && !root.busy ? root.icons.preview
    : root.showsResult ? (root.result.ok ? root.icons.done : root.icons.failed)
    : root.shownFiles.length > 1 ? root.icons.files
    : root.shownFiles.length === 1 ? root.icons.file
    : root.icons.drop

  // What the arc round the ring shows: a fraction once one is known, else it
  // chases round (see `spinner`).
  readonly property bool working: root.busy || root.engineState === "setup"
  readonly property real workFraction: root.busy ? root.progress
    : root.setupStep && root.setupStep.name === "download" && root.lock ? Math.min(1, root.downloaded / root.lock.size)
    : 0

  // ------------------------------------------------------------ files on disk

  Process {
    id: machineProc
    command: ["uname", "-m"]
    running: true
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: root.machine = String(text || "").trim() || "unknown"
    }
  }

  // Shipped with the plugin: the one engine archive this version accepts.
  FileView {
    path: String(Qt.resolvedUrl("engine.lock.json")).replace(/^file:\/\//, "")
    printErrors: false
    onLoaded: root.lockText = text()
    onLoadFailed: root.lockText = "{}"
  }

  onLockChanged: if (lock && !lock.ok) engineState = "blocked"

  FileView {
    id: catalogFile
    path: root.enginePaths ? root.enginePaths.catalog : ""
    printErrors: false
    onLoaded: root.catalogLoaded(text())
    // No catalogue: not set up yet. (An empty path, before the lock is read, is not an answer.)
    onLoadFailed: if (root.enginePaths && root.engineState !== "setup") {
      root.catalog = null
      root.engineState = "missing"
    }
  }

  FileView {
    id: choicesFile
    path: root.settingsDir + "/formats.json"
    watchChanges: true
    atomicWrites: true
    printErrors: false
    onFileChanged: reload()
    onLoaded: root.choices = Model.parseChoices(text())
    onLoadFailed: root.choices = ({})
  }

  // ------------------------------------------------------------ processes

  // A command whose output is read when it ends. A process can exit before
  // its output has all arrived, so the answer comes only once both have
  // happened: the exit, and the end of each collected stream (`streams`).
  // Read too early, a collector can still hold the previous run's text.
  component Job: Process {
    property int streams: 1
    property int exitCode: 0
    property int waiting: 0
    signal finished(int exitCode)
    function begin() {
      exitCode = 0
      waiting = streams + 1
      running = true
    }
    function step() {
      if (waiting > 0 && --waiting === 0) finished(exitCode)
    }
    onExited: function(code) {
      exitCode = code
      step()
    }
  }

  Job {
    id: setupProc
    streams: 2
    stdout: StdioCollector { id: setupOut; waitForEnd: true; onStreamFinished: setupProc.step() }
    stderr: StdioCollector { id: setupErr; waitForEnd: true; onStreamFinished: setupProc.step() }
    onFinished: function(exitCode) { root.setupStepExited(exitCode, setupOut.text, setupErr.text) }
  }

  // How much of the archive has arrived, for the arc and the centre text.
  Timer {
    interval: 400
    repeat: true
    running: root.setupStep !== null && root.setupStep.name === "download"
    onTriggered: if (!sizeProc.running) {
      sizeProc.command = ["stat", "--format=%s", "--", root.enginePaths.archive]
      sizeProc.running = true
    }
  }

  Process {
    id: sizeProc
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        var bytes = parseInt(String(text || "").trim(), 10)
        if (bytes > 0 && root.setupStep && root.setupStep.name === "download") root.downloaded = bytes
      }
    }
  }

  Process {
    id: toolsProc
    environment: root.engineEnvironment
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        var tools = Model.parseTools(text)
        // Only a real change: a new array would rebuild every list and ring.
        if (tools && JSON.stringify(tools) !== JSON.stringify(root.installedTools)) root.installedTools = tools
        if (tools) root.toolsKnown = true
      }
    }
  }

  Job {
    id: checkProc
    stdout: StdioCollector { id: checkOut; waitForEnd: true; onStreamFinished: checkProc.step() }
    onFinished: root.filesChecked(checkOut.text)
  }

  Job {
    id: resultsProc
    stdout: StdioCollector { id: resultsOut; waitForEnd: true; onStreamFinished: resultsProc.step() }
    onFinished: root.resultsSaved(resultsOut.text)
  }

  Job {
    id: convertProc
    environment: root.engineEnvironment
    stdout: StdioCollector { id: convertOut; waitForEnd: true; onStreamFinished: convertProc.step() }
    stderr: SplitParser { onRead: function(line) { root.convertLine(line) } }
    onFinished: function(exitCode) { root.finishConvert(exitCode, convertOut.text) }
  }

  // The desktop's file chooser, through pick-files.py: it answers with file
  // URIs, so a file name containing a newline stays one file. (Omarchy's
  // omarchy-file-select prints decoded paths a line each, which can't.)
  Job {
    id: pickProc
    command: ["python3", "-I", root.scriptPath("pick-files.py"), strings.t("picker.title")]
    stdout: StdioCollector { id: pickOut; waitForEnd: true; onStreamFinished: pickProc.step() }
    onFinished: function(exitCode) {
      if (exitCode !== 0) return
      var paths = Model.pickedPaths(pickOut.text)
      if (paths === null) root.showError(strings.t("error.picker"))
      else root.loadFiles(paths)
    }
  }

  // ------------------------------------------------------------ hyprland

  // Window rules for the donut, registered with `hyprctl eval` so the plugin
  // needs no edits to the user's Hyprland config. They only ever match this
  // window (class org.quickshell, title OmaFilee Dial). A config reload wipes
  // Hyprland's Lua state, so they are registered again on config.reloaded;
  // the version guard stops a shell restart from adding duplicates.
  readonly property string hyprLua: [
    "local V = 'omafilee-6'",
    "if _G.omafilee_rules == V then return end",
    "_G.omafilee_rules = V",
    "local GAP, SHADOW = " + Math.round(Style.gapsOut) + ", " + Math.round(root.shadowMargin),
    "local MATCH = { class = '^org\\\\.quickshell$', title = '^OmaFilee Dial$' }",
    "local function ours(w) return w and w.class == 'org.quickshell' and w.title == 'OmaFilee Dial' end",
    // The usable area of a monitor: inside the bar and other reserved edges.
    "local function area(m)",
    "  local r = m.reserved",
    "  return m.x + r.left, m.y + r.top, m.x + m.width / m.scale - r.right, m.y + m.height / m.scale - r.bottom",
    "end",
    // The saved spot (set by the plugin, see placementLua), else top-right
    // under the bar with the transparent shadow margin hanging past the corner.
    "local function place()",
    "  return _G.omafilee_place or { x = 'right', dx = GAP - SHADOW, y = 'top', dy = GAP - SHADOW }",
    "end",
    // Where the dial goes on a monitor: always pulled fully inside the usable
    // area, give or take the shadow, so it can never be lost off-screen.
    // FileeModel.pointFor is the same in JavaScript, with tests.
    "local function point(m, w, h)",
    "  local L, T, R, B = area(m)",
    "  local p = place()",
    "  local x = p.x == 'left' and L + p.dx or R - p.dx - w",
    "  local y = p.y == 'top' and T + p.dy or B - p.dy - h",
    "  x = math.max(L - SHADOW, math.min(x, R + SHADOW - w))",
    "  y = math.max(T - SHADOW, math.min(y, B + SHADOW - h))",
    "  return math.floor(x), math.floor(y)",
    "end",
    "hl.window_rule({",
    "  match = MATCH,",
    "  tag = '-default-opacity', float = true, pin = true, no_initial_focus = true, no_dim = true,",
    "  opacity = '1 1', border_size = 0, rounding = 0, no_shadow = true, no_blur = true,",
    // The dial draws its own opening and closing (see `donut`): Hyprland
    // animating the window as well would show any placement as a slide.
    "  no_anim = true,",
    "})",
    // Omarchy 4.6 gives every floating window a titlebar (the hyprbars
    // plugin), with minimize, maximize, tile and close. None of those suit a
    // fixed, pinned dial or the fixed-size Formats window, which have their own
    // ways to close, so both opt out the way Omarchy's own overlays do. Only
    // where the plugin is loaded: the rule means nothing to Hyprland without it.
    "if hl.plugin and hl.plugin.hyprbars then",
    "  hl.window_rule({ match = MATCH, ['hyprbars:no_bar'] = true })",
    "  hl.window_rule({ match = { class = '^org\\\\.quickshell$', title = '^OmaFilee Formats$' }, ['hyprbars:no_bar'] = true })",
    "end",
    // Places the dial before it maps, so it appears where it will stay. A
    // named rule: registering it again replaces it.
    "local function placing_rule()",
    "  local L, T, R, B = area(hl.get_active_monitor())",
    "  local p = place()",
    "  hl.window_rule({ name = 'omafilee-dial-place', match = MATCH, move = {",
    "    p.x == 'left' and tostring(math.floor(L + p.dx)) or '(' .. math.floor(R - p.dx) .. '-window_w)',",
    "    p.y == 'top' and tostring(math.floor(T + p.dy)) or '(' .. math.floor(B - p.dy) .. '-window_h)',",
    "  } })",
    "end",
    "placing_rule()",
    "local function settle(w)",
    "  local x, y = point(w.monitor or hl.get_active_monitor(), w.size.x, w.size.y)",
    "  if math.abs(w.at.x - x) > 1 or math.abs(w.at.y - y) > 1 then",
    "    hl.dispatch(hl.dsp.window.move({ x = x, y = y, window = w }))",
    "  end",
    "end",
    // On another monitor than the rule assumed, or a spot that no longer fits: correct it.
    "hl.on('window.open', function(w) if ours(w) then settle(w) end end)",
    // The plugin calls this after changing _G.omafilee_place.
    "_G.omafilee_place_changed = function()",
    "  placing_rule()",
    "  for _, w in ipairs(hl.get_windows({ class = 'org.quickshell' })) do",
    "    if w.mapped and ours(w) then settle(w) end",
    "  end",
    "end",
    // Hyprland has no always-on-top rule; raise the donut whenever focus moves.
    "hl.on('window.active', function()",
    "  for _, w in ipairs(hl.get_windows({ class = 'org.quickshell' })) do",
    "    if w.mapped and ours(w) then",
    "      hl.dispatch(hl.dsp.window.alter_zorder({ mode = 'top', window = w }))",
    "    end",
    "  end",
    "end)"
  ].join("\n")

  // ------------------------------------------------------------ position

  // Where the user last left the dial (see FileeModel's position section).
  property var placement: null
  // Closing: the dial stays up a moment while its position is read.
  property bool closing: false

  function sendPlacement() {
    placeProc.command = ["hyprctl", "eval",
      "_G.omafilee_place = " + Model.placementLua(root.placement) + "; if _G.omafilee_place_changed then _G.omafilee_place_changed() end"]
    if (!placeProc.running) placeProc.running = true
  }

  function setPlacement(placement) {
    if (JSON.stringify(placement) === JSON.stringify(root.placement)) return
    root.placement = placement
    positionFile.setText(placement ? JSON.stringify(placement) + "\n" : "{}\n")
    root.sendPlacement()
  }

  function resetPosition() {
    root.setPlacement(null)
  }

  // Both answers in: save where the dial is, then hide it.
  function positionRead() {
    if (!root.closing || clientsProc.waiting > 0 || monitorsProc.waiting > 0) return
    var clients = null, monitors = null
    try { clients = JSON.parse(clientsOut.text) } catch (e) {}
    try { monitors = JSON.parse(monitorsOut.text) } catch (e) {}
    var dial = Array.isArray(clients) ? clients.find(function(c) { return c && c.class === "org.quickshell" && c.title === "OmaFilee Dial" }) : null
    var monitor = dial && Array.isArray(monitors) ? monitors.find(function(m) { return m && m.id === dial.monitor }) : null
    var margin = Math.round(root.shadowMargin)
    var placement = Model.placementOf(dial, monitor, margin)
    // Left where it starts: the default, not a saved spot.
    if (Model.isDefaultPlacement(placement, margin, Math.round(Style.gapsOut))) root.setPlacement(null)
    else if (placement) root.setPlacement(placement)
    root.positionPending = false
    root.finishClose()
  }

  // Hidden once the position is read and the shrink has played.
  function finishClose() {
    if (!root.closing || root.positionPending || vanishAnim.running) return
    root.closing = false
    root.opened = false
  }

  FileView {
    id: positionFile
    path: root.settingsDir + "/position.json"
    atomicWrites: true
    printErrors: false
    onLoaded: {
      root.placement = Model.parsePlacement(text())
      root.sendPlacement()
    }
  }

  Process { id: placeProc }
  Job {
    id: clientsProc
    command: ["hyprctl", "-j", "clients"]
    stdout: StdioCollector { id: clientsOut; waitForEnd: true; onStreamFinished: clientsProc.step() }
    onFinished: root.positionRead()
  }
  Job {
    id: monitorsProc
    command: ["hyprctl", "-j", "monitors"]
    stdout: StdioCollector { id: monitorsOut; waitForEnd: true; onStreamFinished: monitorsProc.step() }
    onFinished: root.positionRead()
  }
  // Hyprland didn't answer in time: close anyway, keeping the last position.
  Timer {
    interval: 600
    running: root.closing
    onTriggered: {
      root.positionPending = false
      vanishAnim.stop()
      root.finishClose()
    }
  }

  function installHyprRules() {
    if (!hyprRulesProc.running) hyprRulesProc.running = true
  }

  Process {
    id: hyprRulesProc
    command: ["hyprctl", "eval", root.hyprLua]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        var out = String(text || "").trim()
        if (out !== "" && out !== "ok") console.warn("omafilee: hyprctl eval:", Model.cap(out))
      }
    }
    onExited: root.sendPlacement()
  }

  Connections {
    target: Hyprland
    function onRawEvent(event) {
      if (event.name === "configreloaded") root.installHyprRules()
    }
  }

  Component.onCompleted: {
    Quickshell.execDetached(["mkdir", "-p", "--", root.settingsDir])
    // Private copies left by a shell that stopped mid-conversion.
    Quickshell.execDetached(["rm", "-rf", "--", root.stagingRoot])
    installHyprRules()
  }

  FormatsWindow {
    id: formatsWindow
    visible: root.formatsOpen && root.ready
    catalog: root.catalog
    choices: root.choices
    installedTools: root.installedTools
    toolsKnown: root.toolsKnown
    preferredWheelId: root.filesWheel ? root.filesWheel.id : ""
    texts: strings
    onChoiceChanged: function(wheel, presetId, enabled) { root.setChoice(wheel, presetId, enabled) }
    onResetRequested: function(wheelId) { root.resetChoices(wheelId) }
    onOrderChanged: function(wheel, presetIds) { root.setOrder(wheel, presetIds) }
    onResetPositionRequested: root.resetPosition()
    positionMoved: root.placement !== null
    onCloseRequested: root.formatsOpen = false
    onVisibleChanged: if (visible) root.refreshTools()
  }

  // ------------------------------------------------------------ window

  FloatingWindow {
    id: win
    // The Hyprland rules above match this title exactly.
    title: "OmaFilee Dial"
    // Closed by Hyprland rather than by OmaFilee (Super + W, say): mark the
    // dial closed in the shell too, so the bar button and the dial agree.
    onClosed: if (root.opened && !root.closing)
      Quickshell.execDetached(["omarchy-shell", "-q", "shell", "hide", "daniel-marr.omafilee"])
    visible: root.opened
    implicitWidth: root.side
    implicitHeight: root.side
    // Fixed size, so Super+right-drag can't stretch the donut.
    minimumSize: Qt.size(root.side, root.side)
    maximumSize: Qt.size(root.side, root.side)
    color: "transparent"
    // Only the donut takes input; the transparent corners pass clicks through.
    mask: Region { item: hitCircle; shape: RegionShape.Ellipse }

    Item {
      id: hitCircle
      anchors.centerIn: parent
      width: 2 * (root.outerRadius + root.popOut)
      height: width
    }

    Item {
      id: donut
      anchors.fill: parent
      transformOrigin: Item.Center

      Canvas {
        id: ring
        anchors.fill: parent
        antialiasing: true

        property int hoverIndex: root.hoverIndex
        property int activeIndex: root.busy && root.activeSlice
          ? root.slices.findIndex(function(s) { return s.id === root.activeSlice.id }) : -1
        property int count: root.slices.length
        property color fg: root.fg
        property color bg: root.bg
        property color border: root.border
        property color accent: root.accent
        property bool dimmed: root.busy
        onHoverIndexChanged: requestPaint()
        onActiveIndexChanged: requestPaint()
        onCountChanged: requestPaint()
        onFgChanged: requestPaint()
        onBgChanged: requestPaint()
        onBorderChanged: requestPaint()
        onAccentChanged: requestPaint()
        onDimmedChanged: requestPaint()
        Connections {
          target: root
          function onSlicesChanged() { ring.requestPaint() }
        }

        function css(c, a) {
          return Qt.rgba(c.r, c.g, c.b, a === undefined ? c.a : a)
        }

        onPaint: {
          var ctx = getContext("2d")
          ctx.reset()
          var cx = width / 2
          var cy = height / 2
          var r2 = root.outerRadius
          var r1 = root.innerRadius
          var gapPx = Style.space(3)

          // Soft drop shadow so the donut lifts off any wallpaper.
          var shadowR = r2 + root.shadowMargin
          var g = ctx.createRadialGradient(cx, cy + 4, r2 - 18, cx, cy + 4, shadowR)
          g.addColorStop(0, "rgba(0,0,0,0.22)")
          g.addColorStop(1, "rgba(0,0,0,0)")
          ctx.fillStyle = g
          ctx.beginPath()
          ctx.arc(cx, cy + 4, shadowR, 0, 2 * Math.PI)
          ctx.fill()

          // Solid backplate, so the gaps between slices read as dividers
          // rather than windows onto whatever is behind the donut.
          ctx.beginPath()
          ctx.arc(cx, cy, r2, 0, 2 * Math.PI)
          ctx.fillStyle = Qt.darker(bg, 1.35)
          ctx.fill()

          var n = count
          if (n === 0) {
            ctx.beginPath()
            ctx.arc(cx, cy, r2, 0, 2 * Math.PI)
            ctx.moveTo(cx + r1, cy)
            ctx.arc(cx, cy, r1, 0, 2 * Math.PI)
            ctx.fillRule = Qt.OddEvenFill
            ctx.fillStyle = css(bg, 1)
            ctx.fill()
            ctx.lineWidth = Math.max(1, Style.space(1.5))
            ctx.strokeStyle = css(border, 0.7)
            ctx.stroke()
            return
          }

          var span = 2 * Math.PI / n
          for (var i = 0; i < n; i++) {
            var hot = i === hoverIndex || i === activeIndex
            var needs = root.slices[i].state === "needs"
            var mid = i * span
            var off = hot ? root.popOut : 0
            var ox = cx + off * Math.sin(mid)
            var oy = cy - off * Math.cos(mid)
            var ho = Math.max(0.001, span / 2 - gapPx / 2 / r2)
            var hi = Math.max(0.001, span / 2 - gapPx / 2 / r1)
            // Canvas angles run clockwise from 3 o'clock; ours from 12.
            ctx.beginPath()
            ctx.arc(ox, oy, r2, mid - ho - Math.PI / 2, mid + ho - Math.PI / 2, false)
            ctx.arc(ox, oy, r1, mid + hi - Math.PI / 2, mid - hi - Math.PI / 2, true)
            ctx.closePath()
            ctx.fillStyle = css(bg, 1)
            ctx.fill()
            if (hot && !needs) {
              ctx.fillStyle = css(accent, 0.28)
              ctx.fill()
            }
            ctx.lineWidth = Math.max(1, Style.space(hot ? 2 : 1.25))
            ctx.strokeStyle = hot ? css(needs ? border : accent, 1) : css(border, dimmed || needs ? 0.25 : 0.55)
            ctx.stroke()
          }
        }
      }

      // Slice labels, centred in each slice's band.
      Repeater {
        model: root.slices

        Text {
          id: label
          required property var modelData
          required property int index
          readonly property real span: 2 * Math.PI / root.slices.length
          readonly property real mid: index * span
          readonly property bool hot: index === root.hoverIndex
          readonly property real radius: (root.outerRadius + root.innerRadius) / 2 + (hot ? root.popOut : 0)
          readonly property real band: root.outerRadius - root.innerRadius - Style.space(10)
          readonly property real chord: 2 * radius * Math.sin(Math.min(Math.PI / 2, span / 2)) - Style.space(8)

          textFormat: Text.PlainText
          text: root.sliceTitle(modelData)
          width: Math.max(Style.space(36), Math.min(band, chord))
          x: root.side / 2 + radius * Math.sin(mid) - width / 2
          y: root.side / 2 - radius * Math.cos(mid) - height / 2
          horizontalAlignment: Text.AlignHCenter
          wrapMode: Text.Wrap
          maximumLineCount: 2
          elide: Text.ElideRight
          color: hot ? root.fg : Util.alpha(root.fg, 0.85)
          // Faded: not the one converting, or inactive (needs an optional tool).
          opacity: (root.busy && root.activeSlice && root.activeSlice.id !== modelData.id) || modelData.state === "needs" ? 0.4 : 1
          font.family: root.fontFamily
          font.pixelSize: root.slices.length > 8 ? Style.font.caption : Style.font.bodySmall
          font.bold: hot
        }
      }

      // Progress round the ring: the fraction done once the engine or the
      // download reports one, else a short arc chasing round.
      Canvas {
        id: spinner
        anchors.fill: parent
        visible: root.working
        property color accent: root.accent
        property real fraction: root.workFraction
        readonly property bool measured: fraction > 0
        onAccentChanged: requestPaint()
        onFractionChanged: requestPaint()
        onVisibleChanged: if (visible) requestPaint()
        onPaint: {
          var ctx = getContext("2d")
          ctx.reset()
          ctx.lineWidth = Style.space(4)
          ctx.lineCap = "round"
          ctx.strokeStyle = ring.css(accent, 1)
          ctx.beginPath()
          ctx.arc(width / 2, height / 2, root.outerRadius + root.popOut + Style.space(4), -Math.PI / 2,
            -Math.PI / 2 + 2 * Math.PI * (measured ? Math.min(fraction, 0.999) : 0.25))
          ctx.stroke()
        }
        rotation: measured ? 0 : chase.angle
        NumberAnimation {
          id: chase
          property real angle: 0
          target: chase
          property: "angle"
          running: spinner.visible && !spinner.measured
          from: 0
          to: 360
          duration: 1100
          loops: Animation.Infinite
        }
      }

      // The hole: drop target, file summary, status and result.
      Rectangle {
        id: hole
        anchors.centerIn: parent
        width: 2 * (root.innerRadius - Style.space(4))
        height: width
        radius: width / 2
        color: root.hover.kind === "center" && (root.dragActive || root.files.length > 0 || root.result || !root.ready)
          ? Qt.tint(root.bg, Util.alpha(root.accent, 0.22)) : root.bg
        border.width: Math.max(1, Style.space(root.dragActive && root.hover.kind === "center" ? 2 : 1.5))
        border.color: root.dragActive && root.hover.kind === "center" ? root.accent : Util.alpha(root.border, 0.8)

        Column {
          anchors.centerIn: parent
          width: hole.width * 0.82
          spacing: Style.space(1)

          Text {
            textFormat: Text.PlainText
            anchors.horizontalCenter: parent.horizontalCenter
            text: root.centerIcon
            color: root.failed ? Commons.Color.urgent : root.accent
            font.family: root.fontFamily
            font.pixelSize: Math.min(Style.font.display, Math.round(hole.width * 0.16))
          }

          Text {
            textFormat: Text.PlainText
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            // A file name stays on one line, shortened in the middle; a file
            // type's name ("Text & Markdown") wraps to fit the hole.
            readonly property bool wraps: root.previewing && !root.hoverSlice
            wrapMode: wraps ? Text.Wrap : Text.NoWrap
            maximumLineCount: wraps ? 2 : 1
            elide: wraps ? Text.ElideRight : Text.ElideMiddle
            text: root.centerTitle
            color: root.fg
            font.family: root.fontFamily
            font.pixelSize: Math.min(Style.font.body, Math.round(hole.width * 0.09))
            font.bold: true
          }

          Text {
            textFormat: Text.PlainText
            // The hole narrows below its middle: short lines, sized to it.
            width: hole.width * 0.72
            anchors.horizontalCenter: parent.horizontalCenter
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            maximumLineCount: 2
            elide: Text.ElideRight
            visible: text !== ""
            text: root.centerSubtitle
            color: root.failed ? Commons.Color.urgent : Util.alpha(root.fg, 0.6)
            font.family: root.fontFamily
            font.pixelSize: Math.min(Style.font.caption, Math.round(hole.width * 0.072))
          }
        }
      }

      // Click a slice or the hole. Moving is Hyprland's Super+drag.
      MouseArea {
        id: pointer
        anchors.fill: parent
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        cursorShape: (root.hover.kind === "slice" && root.files.length > 0 && !root.busy)
          || (root.hover.kind === "center" && root.engineState !== "starting" && root.engineState !== "blocked")
          ? Qt.PointingHandCursor : Qt.ArrowCursor

        onPositionChanged: function(mouse) { root.hover = root.hitAt(mouse.x, mouse.y) }
        onClicked: function(mouse) { root.clicked(root.hitAt(mouse.x, mouse.y), mouse.button) }
        onExited: root.hover = { kind: "outside", index: -1 }
        // The wheel turns the donut to its next face, as in Filee.
        onWheel: function(wheel) {
          if (!root.busy && wheel.angleDelta.y !== 0) root.turnFace()
        }
      }

      // Holding dragged files over "More" turns to the next face.
      Timer {
        interval: 700
        running: root.dragActive && root.hoverSlice !== null && root.hoverSlice.state === Model.MORE
        onTriggered: root.turnFace()
      }

      DropArea {
        anchors.fill: parent
        keys: ["text/uri-list"]

        function pathsOf(drag) {
          return (drag.urls || []).map(function(u) { return Model.urlToPath(u.toString()) })
        }

        onEntered: function(drag) {
          if (!root.ready) return
          root.dragFiles = Model.toFiles(pathsOf(drag), root.catalog.extMap)
          root.dragActive = true
          root.hover = root.hitAt(drag.x, drag.y)
          drag.accept(Qt.CopyAction)
        }
        onPositionChanged: function(drag) { root.hover = root.hitAt(drag.x, drag.y) }
        onExited: {
          root.dragActive = false
          root.dragFiles = []
          root.hover = { kind: "outside", index: -1 }
        }
        onDropped: function(drop) {
          if (!root.ready) return
          var hit = root.hitAt(drop.x, drop.y)
          var slice = hit.kind === "slice" ? root.slices[hit.index] : null
          root.holdFace = slice !== null && slice.state === Model.MORE
          root.loadFiles(pathsOf(drop))
          root.holdFace = false
          root.dragActive = false
          root.dragFiles = []
          root.hover = hit
          drop.accept(Qt.CopyAction)
          if (slice && !root.previewing) root.sliceChosen(slice)
        }
      }
    }
  }
}
