import QtQuick
import Quickshell
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "FileeModel.js" as Model

// The format switches: one list per file type, a switch beside every
// conversion Filee offers for it. What is switched on is what the ring shows
// for files of that type; while this window is open the donut previews the
// type selected here.
//
// Conversions that need software that isn't installed are inactive: faded,
// listed last, off unless the user switches them on, each naming what it
// needs with a link to its website. OmaFilee never installs them; once they
// are installed their conversions move up into the active list.
//
// An ordinary window. Its fixed size makes Hyprland float it.
FloatingWindow {
  id: win

  property var catalog: null
  property var choices: ({})
  property var installedTools: []
  property bool toolsKnown: false
  // The wheel of the files on the donut, shown first when the window opens.
  property string preferredWheelId: ""
  property var texts: null

  signal choiceChanged(var wheel, string presetId, bool enabled)
  // The active rows, top to bottom, after the user dragged one.
  signal orderChanged(var wheel, var presetIds)
  signal resetRequested(string wheelId)
  signal resetPositionRequested()
  // The dial has been moved from its default spot.
  property bool positionMoved: false
  signal closeRequested()

  // Dropped folders have their own wheel in Filee; the donut takes files only.
  readonly property var wheels: catalog ? catalog.wheels.filter(function(w) { return w.id !== "folders" }) : []
  property string wheelId: ""
  readonly property var wheel: wheels.find(function(w) { return w.id === win.wheelId }) || (wheels.length > 0 ? wheels[0] : null)

  // The list: conversions that work now in list order, which is ring order,
  // then a header and the inactive ones.
  readonly property var rows: {
    if (!win.wheel) return []
    var defaults = Model.defaultIds(win.catalog, win.wheel, win.installedTools)
    var ready = []
    var advanced = []
    Model.listOrder(win.catalog, win.wheel, win.choices, win.installedTools).forEach(function(id) {
      var preset = win.catalog.presetById[id]
      var a = Model.wheelAvailability(win.catalog, win.wheel, preset, win.installedTools)
      var formatted = preset.target in win.catalog.formats
      // Plain text for an active row; for an inactive one, styled text whose
      // only markup is the tool links (the target is escaped).
      var row = { header: false, key: id, name: preset.name,
        detail: a.state !== "needs" ? (formatted ? win.t("formats.to").arg(preset.target) : "")
          : Model.escapeHtml(win.t(formatted ? "formats.to.needs" : "formats.needs")).replace("%1", Model.toolLinks(a.missing))
              .replace("%2", Model.escapeHtml(preset.target)),
        advanced: a.state === "needs", enabled: Model.isEnabled(win.wheel, win.choices, id, defaults) }
      if (row.advanced) advanced.push(row)
      else ready.push(row)
    })
    if (advanced.length === 0) return ready
    return ready.concat([{ header: true, key: "", name: win.t("formats.advanced"), detail: "", advanced: false, enabled: false }], advanced)
  }

  // The list view's model, changed in place: a switch thrown updates its own
  // row, so the list keeps its scroll position. Only a different file type or
  // a different set of rows refills it.
  ListModel { id: rowModel }
  property string shownWheelId: ""

  function syncRows() {
    if (win.dragging) return
    var rows = win.rows
    var wheelId = win.wheel ? win.wheel.id : ""
    var same = win.shownWheelId === wheelId && rowModel.count === rows.length
    for (var i = 0; same && i < rows.length; i++)
      same = rowModel.get(i).key === rows[i].key && rowModel.get(i).header === rows[i].header
    if (!same) {
      // Refilled: back to the top for another file type, else where it was.
      var keep = win.shownWheelId === wheelId ? list.contentY : -1
      rowModel.clear()
      rows.forEach(function(row) { rowModel.append(row) })
      win.shownWheelId = wheelId
      if (keep < 0) list.positionViewAtBeginning()
      else list.contentY = Math.min(keep, Math.max(list.originY, list.originY + list.contentHeight - list.height))
      return
    }
    // Same rows: update what can change in place (a switch, or what an
    // inactive conversion still needs after one of its tools is installed).
    rows.forEach(function(row, index) {
      var shown = rowModel.get(index)
      if (shown.enabled !== row.enabled) rowModel.setProperty(index, "enabled", row.enabled)
      if (shown.detail !== row.detail) rowModel.setProperty(index, "detail", row.detail)
    })
  }

  onRowsChanged: syncRows()

  // ------------------------------------------------------------ dragging

  // A row is dragged by its handle: it moves through the active rows (never
  // into the inactive ones) as the pointer passes them, and the new order is
  // sent once it is dropped.
  property bool dragging: false
  readonly property int activeCount: {
    for (var i = 0; i < win.rows.length; i++) if (win.rows[i].header || win.rows[i].advanced) return i
    return win.rows.length
  }

  function dragTo(from, y) {
    var to = list.indexAt(Style.space(10), y)
    if (to < 0) to = y < list.originY + Style.space(10) ? 0 : win.activeCount - 1
    to = Math.min(to, win.activeCount - 1)
    if (to !== from && to >= 0) rowModel.move(from, to, 1)
    // Near the top or bottom edge, scroll so the rest of the list is reachable.
    var edge = Style.space(36)
    var bottom = list.originY + Math.max(0, list.contentHeight - list.height)
    if (y - list.contentY < edge) list.contentY = Math.max(list.originY, list.contentY - Style.space(12))
    else if (list.contentY + list.height - y < edge) list.contentY = Math.min(bottom, list.contentY + Style.space(12))
  }

  function dropped() {
    win.dragging = false
    var ids = []
    for (var i = 0; i < win.activeCount && i < rowModel.count; i++) ids.push(rowModel.get(i).key)
    win.orderChanged(win.wheel, ids)
    win.syncRows()
  }
  Component.onCompleted: syncRows()

  // Scrolls a list by mouse wheel or touchpad, faster than Qt's own: a
  // touchpad's pixels go three to one, a wheel notch moves three rows. It
  // lies over the list and takes only the wheel; clicks pass through.
  component WheelScroller: MouseArea {
    property Flickable view: null
    anchors.fill: view
    acceptedButtons: Qt.NoButton
    onWheel: function(event) {
      var delta = event.pixelDelta.y !== 0 ? event.pixelDelta.y * 3 : event.angleDelta.y / 120 * Style.space(132)
      var bottom = view.originY + Math.max(0, view.contentHeight - view.height)
      view.contentY = Math.max(view.originY, Math.min(bottom, view.contentY - delta))
      event.accepted = true
    }
  }
  readonly property bool changed: win.wheel !== null && win.wheel.id in win.choices
  readonly property color fg: Commons.Color.popups.text
  readonly property color bg: Qt.rgba(Commons.Color.popups.background.r, Commons.Color.popups.background.g, Commons.Color.popups.background.b, 1)
  readonly property color line: Commons.Color.popups.border
  readonly property color accent: Commons.Color.accent
  readonly property string fontFamily: Style.font.family
  readonly property real pad: Style.space(16)
  readonly property real dim: 0.4
  readonly property var icons: ({ drag: String.fromCodePoint(0xF01DD), close: String.fromCodePoint(0xF0156) })

  function t(key) {
    return win.texts ? win.texts.t(key) : key
  }

  // Each opening starts from the top of both lists.
  onVisibleChanged: if (visible) {
    if (preferredWheelId !== "" && preferredWheelId !== "folders") wheelId = preferredWheelId
    types.positionViewAtBeginning()
    list.positionViewAtBeginning()
  }
  onClosed: win.closeRequested()

  title: "OmaFilee Formats"
  implicitWidth: Style.space(620)
  implicitHeight: Style.space(560)
  minimumSize: Qt.size(implicitWidth, implicitHeight)
  maximumSize: Qt.size(implicitWidth, implicitHeight)
  color: win.bg

  Item {
    anchors.fill: parent
    focus: true
    Keys.onEscapePressed: win.closeRequested()

    // ---------------------------------------------------------- file types

    ListView {
      id: types
      anchors { left: parent.left; top: parent.top; bottom: resetPosition.top; margins: win.pad }
      width: Style.space(170)
      clip: true
      boundsBehavior: Flickable.StopAtBounds
      spacing: Style.space(2)
      model: win.wheels

      delegate: Button {
        required property var modelData
        width: types.width
        text: modelData.name
        leftAlign: true
        foreground: win.fg
        accent: win.accent
        selected: win.wheel !== null && modelData.id === win.wheel.id
        onClicked: win.wheelId = modelData.id
      }
    }

    WheelScroller { view: types }

    // Puts the dial back in its default spot, top-right under the bar.
    Button {
      id: resetPosition
      anchors { left: parent.left; bottom: parent.bottom; margins: win.pad }
      width: types.width
      text: win.t("formats.resetPosition")
      foreground: win.fg
      accent: win.accent
      bordered: true
      enabled: win.positionMoved
      opacity: win.positionMoved ? 1 : win.dim
      onClicked: win.resetPositionRequested()
    }

    Rectangle {
      id: divider
      anchors { left: types.right; top: parent.top; bottom: parent.bottom; leftMargin: win.pad }
      width: 1
      color: Util.alpha(win.line, 0.6)
    }

    // ---------------------------------------------------------- switches

    Item {
      id: header
      anchors { left: divider.right; right: parent.right; top: parent.top; margins: win.pad }
      height: Math.max(heading.implicitHeight, reset.implicitHeight)

      Column {
        id: heading
        anchors { left: parent.left; right: reset.left; rightMargin: win.pad; verticalCenter: parent.verticalCenter }
        spacing: Style.space(2)

        Text {
          textFormat: Text.PlainText
          width: parent.width
          elide: Text.ElideRight
          text: win.wheel ? win.wheel.name : ""
          color: win.fg
          font.family: win.fontFamily
          font.pixelSize: Style.font.subtitle
          font.bold: true
        }

        Text {
          textFormat: Text.PlainText
          width: parent.width
          wrapMode: Text.Wrap
          text: win.t("formats.intro")
          color: Util.alpha(win.fg, 0.6)
          font.family: win.fontFamily
          font.pixelSize: Style.font.caption
        }
      }

      // Closes Formats. The window has no titlebar (see Converter.qml's rules);
      // Escape and a right-click on the bar button close it too.
      Button {
        id: closeButton
        anchors { right: parent.right; verticalCenter: parent.verticalCenter }
        iconText: win.icons.close
        tooltipText: win.t("formats.close")
        foreground: win.fg
        accent: win.accent
        onClicked: win.closeRequested()
      }

      Button {
        id: reset
        anchors { right: closeButton.left; rightMargin: Style.space(6); verticalCenter: parent.verticalCenter }
        text: win.t("formats.reset")
        foreground: win.fg
        accent: win.accent
        bordered: true
        enabled: win.changed
        opacity: win.changed ? 1 : win.dim
        onClicked: if (win.wheel) win.resetRequested(win.wheel.id)
      }
    }

    ListView {
      id: list
      anchors { left: divider.right; right: parent.right; top: header.bottom; bottom: parent.bottom; margins: win.pad; rightMargin: Style.space(6) }
      clip: true
      boundsBehavior: Flickable.StopAtBounds
      model: rowModel

      delegate: Item {
        id: row
        required property int index
        required property bool header
        required property string key
        required property string name
        required property string detail
        required property bool advanced
        required property bool enabled
        width: list.width - Style.space(10)
        z: handleMouse.pressed ? 1 : 0
        height: header ? sectionTitle.implicitHeight + Style.space(18) : Math.max(Style.space(44), names.implicitHeight + Style.space(12))

        // "Advanced": the start of the greyed-out conversions.
        Column {
          visible: row.header
          anchors { left: parent.left; right: parent.right; bottom: parent.bottom; bottomMargin: Style.space(4) }
          spacing: Style.space(6)

          Rectangle {
            width: parent.width
            height: 1
            color: Util.alpha(win.line, 0.6)
          }

          Text {
            id: sectionTitle
            textFormat: Text.PlainText
            width: parent.width
            elide: Text.ElideRight
            text: row.header ? row.name : ""
            color: Util.alpha(win.fg, 0.6)
            font.family: win.fontFamily
            font.pixelSize: Style.font.caption
            font.bold: true
          }
        }

        // A conversion. While it is inactive its name and switch are faded;
        // the line naming what it needs stays readable, links and all.
        Rectangle {
          visible: !row.header
          anchors.fill: parent
          radius: Style.cornerRadius
          color: handleMouse.pressed ? Qt.tint(win.bg, Util.alpha(win.accent, 0.12)) : "transparent"

          // The drag handle: active rows only, since inactive ones aren't on the ring.
          Text {
            id: handle
            textFormat: Text.PlainText
            anchors { left: parent.left; verticalCenter: parent.verticalCenter }
            width: Style.space(22)
            text: row.advanced ? "" : win.icons.drag
            color: Util.alpha(win.fg, handleMouse.containsMouse || handleMouse.pressed ? 0.9 : 0.4)
            font.family: win.fontFamily
            font.pixelSize: Style.font.icon

            MouseArea {
              id: handleMouse
              anchors { fill: parent; margins: -Style.space(4) }
              enabled: !row.advanced
              hoverEnabled: true
              preventStealing: true
              cursorShape: pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
              onPressed: win.dragging = true
              onPositionChanged: function(mouse) {
                if (pressed) win.dragTo(row.index, mapToItem(list.contentItem, mouse.x, mouse.y).y)
              }
              onReleased: win.dropped()
              onCanceled: win.dropped()
            }
          }

          Column {
            id: names
            anchors { left: handle.right; right: toggle.left; rightMargin: win.pad; verticalCenter: parent.verticalCenter }
            spacing: Style.space(1)

            Text {
              textFormat: Text.PlainText
              width: parent.width
              elide: Text.ElideRight
              text: row.header ? "" : row.name
              opacity: row.advanced ? win.dim : 1
              color: win.fg
              font.family: win.fontFamily
              font.pixelSize: Style.font.body
            }

            Text {
              width: parent.width
              elide: Text.ElideRight
              visible: text !== ""
              text: row.detail
              textFormat: row.advanced ? Text.StyledText : Text.PlainText
              linkColor: win.accent
              onLinkActivated: function(url) { if (Model.isToolSite(url)) Qt.openUrlExternally(url) }
              color: Util.alpha(win.fg, 0.6)
              font.family: win.fontFamily
              font.pixelSize: Style.font.caption
            }
          }

          ToggleSwitch {
            id: toggle
            visible: !row.header
            anchors { right: parent.right; verticalCenter: parent.verticalCenter }
            checked: row.enabled
            opacity: row.advanced ? win.dim : 1
            busy: !win.toolsKnown
            foreground: win.fg
            accent: win.accent
            onToggled: win.choiceChanged(win.wheel, row.key, !row.enabled)
          }
        }
      }

      // A slim position marker; the list scrolls with the wheel or by dragging.
      Rectangle {
        visible: list.contentHeight > list.height
        anchors.right: parent.right
        width: Style.space(3)
        radius: width / 2
        color: Util.alpha(win.fg, 0.3)
        height: Math.max(Style.space(24), list.height * list.height / Math.max(1, list.contentHeight))
        y: list.height <= 0 || list.contentHeight <= list.height ? 0
          : (list.height - height) * list.contentY / (list.contentHeight - list.height)
      }
    }

    WheelScroller { view: list }
  }
}
