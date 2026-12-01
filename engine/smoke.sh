#!/usr/bin/env bash
# Converts one small file of each kind with a built engine, to catch a build that starts but cannot convert.
#
#   engine/smoke.sh <engine folder>
#
# Uses only what the engine carries: no optional tools, so it runs the same on a build machine and a desktop.
# Each input is made here or by an earlier step.
set -euo pipefail

engine="$(cd -- "${1:?usage: engine/smoke.sh <engine folder>}" && pwd -P)"
work="$(mktemp -d)"
trap 'rm -rf -- "$work"' EXIT
export FILEE_DATA_DIR="$work/data"

# run <expected output> <arguments of "filee-cli convert"...>
run() {
  local expected="$1" log
  shift
  if ! log="$("$engine/filee-cli" convert "$@" 2>&1)" || [[ ! -s "$work/$expected" ]]; then
    printf '%s\n' "$log" >&2
    echo "engine/smoke.sh: convert $* made no $expected" >&2
    exit 1
  fi
  echo "ok  $expected"
}

# convert <input> <target format> <expected output>
convert() { run "$3" "$work/$1" --to "$2"; }

printf 'name,count\nalpha,1\nbeta,2\n' > "$work/table.csv"
printf '# Title\n\nSome *text* in a paragraph.\n' > "$work/note.md"
printf '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="48"><rect width="64" height="48" fill="#3a7"/></svg>\n' > "$work/shape.svg"
printf '1\n00:00:01,000 --> 00:00:02,000\nHello\n' > "$work/lines.srt"

convert table.csv json table.json          # data
convert table.csv xlsx table.xlsx          # spreadsheets
convert table.xlsx pdf table.pdf
convert note.md docx note.docx             # documents
convert note.docx pdf note.pdf
convert note.md epub note.epub             # e-books
convert shape.svg png shape.png            # vector
convert shape.png webp shape.webp          # images
convert shape.png pdf shape.pdf
convert note.pdf png note.png              # PDF
convert lines.srt vtt lines.vtt            # subtitles
run note_files.zip "$work/note.md" --preset zip-all   # archives
convert note_files.zip 7z note_files.7z               # through the bundled 7-Zip

python3 -I - "$engine/catalog.json" <<'PY'
import json, sys
catalog = json.load(open(sys.argv[1]))
presets = {p["id"]: p for p in catalog["presets"]}
assert catalog["schema"] == 2 and len(presets) > 100, "catalogue is too small"
applying = [p for p in presets.values() if p.get("any") or any(p.get("uses", {}).values())]
assert len(applying) > 100, "too few conversions apply to any file type"
for pid, format_id in [("to-pdf", "docx"), ("to-webp", "png"), ("half-size", "jpg"), ("pdf-nup-2", "pdf"), ("to-json", "csv")]:
    assert format_id in presets[pid]["uses"].get("", []), f"{pid} should apply to {format_id} with nothing extra"
for wheel in catalog["wheels"]:
    assert wheel["front"], f"wheel {wheel['id']} has no front"
    assert set(wheel["front"] + wheel["back"]) <= set(presets), f"wheel {wheel['id']} names an unknown preset"
print("ok  catalog.json")
PY
