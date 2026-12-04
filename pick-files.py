#!/usr/bin/python3
"""Asks the desktop's file chooser (the XDG portal) for files, and prints the
URI of each one picked, one per line.

    pick-files.py <title>

The same request omarchy-file-select makes, with one difference: that command
prints decoded paths one per line, and a file name may contain a newline, so
those lines can't always be told apart. A URI never contains one (it is
percent-encoded), so OmaFilee reads these lines back exactly and decodes each
URI itself (FileeModel.urlToPath).

Exit codes: 0 files picked, 1 nothing picked, 2 the chooser failed.
Started by Converter.qml with python3 -I. Standard library and PyGObject only,
as omarchy-file-select uses.
"""

import os
import sys

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib

# A dialog nobody answers would otherwise keep this process alive forever.
ANSWER_TIMEOUT_SEC = 600

EXIT_NOTHING_PICKED = 1
EXIT_CHOOSER_FAILED = 2


def main():
    if len(sys.argv) != 2:
        print("usage: pick-files.py <title>", file=sys.stderr)
        return EXIT_CHOOSER_FAILED
    title = sys.argv[1]

    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    loop = GLib.MainLoop()
    uris = []

    def on_response(connection, sender, path, interface, signal, params):
        code, results = params.unpack()
        if code == 0:
            uris.extend(results.get("uris", []))
        loop.quit()

    def subscribe(path):
        bus.signal_subscribe(
            "org.freedesktop.portal.Desktop",
            "org.freedesktop.portal.Request",
            "Response",
            path,
            None,
            Gio.DBusSignalFlags.NONE,
            on_response,
        )

    # The request path follows from our bus name and the token, so it can be
    # subscribed to before asking: a dialog answered at once can't be missed.
    token = "omafilee%d" % os.getpid()
    sender = bus.get_unique_name()[1:].replace(".", "_")
    predicted = "/org/freedesktop/portal/desktop/request/%s/%s" % (sender, token)
    subscribe(predicted)

    options = {
        "handle_token": GLib.Variant("s", token),
        "multiple": GLib.Variant("b", True),
    }
    handle = bus.call_sync(
        "org.freedesktop.portal.Desktop",
        "/org/freedesktop/portal/desktop",
        "org.freedesktop.portal.FileChooser",
        "OpenFile",
        GLib.Variant("(ssa{sv})", ("", title, options)),
        None,
        Gio.DBusCallFlags.NONE,
        -1,
        None,
    ).unpack()[0]

    # Portals from before the token convention answer on a path of their own.
    if handle != predicted:
        subscribe(handle)

    GLib.timeout_add_seconds(ANSWER_TIMEOUT_SEC, loop.quit)
    loop.run()

    for uri in uris:
        # Percent-encoded already; refuse anything that isn't one URI per line.
        if "\n" in uri or "\r" in uri or "\0" in uri:
            print("pick-files.py: the chooser returned an unusable URI", file=sys.stderr)
            return EXIT_CHOOSER_FAILED
    for uri in uris:
        print(uri)
    return 0 if uris else EXIT_NOTHING_PICKED


if __name__ == "__main__":
    try:
        sys.exit(main())
    except GLib.Error as error:
        print("pick-files.py: %s" % error.message, file=sys.stderr)
        sys.exit(EXIT_CHOOSER_FAILED)
