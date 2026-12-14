#!/usr/bin/env bash
# Pack a folder into parts, upload them and a checksum manifest as Meshive assets, and print the asset ids.
#
# Usage: pack_workspace.sh <source-dir> <meshive-workspace> <asset-name-prefix> [part-size, default 20G [skip-path ...]]
#
# Run it where the data is, for example inside a Runpod pod or a Vast.ai instance. It only reads <source-dir>.
# Each skip-path (a file or folder relative to <source-dir>, such as a public model that the receiving pod downloads
# again) is left out of the parts and of the manifest; the checksums of its files go to mshv-skipped.sha256 in the
# manifest asset, so the downloaded copies can be checked against the source.
# It needs bash, GNU coreutils (split --filter), GNU find, tar and Python 3.10 or newer.
# The Meshive API key comes from MESHIVE_API_KEY, or is asked for on the terminal without echo. It is never taken
# as an argument or written to a file. MESHIVE_BASE_URL is passed on to the meshive CLI when it is set.
# Temporary files (the meshive CLI, the manifest and one part at a time) go to a new folder under ${TMPDIR:-/tmp},
# which must be outside <source-dir> and have the part size (or the data, if smaller) plus 1 GiB free. It is removed
# when the script ends.
#
# The part size takes K, M or G (powers of 1024) or a plain byte count, from 1M to 500G.
# Assets: <prefix>-part-000, <prefix>-part-001, ... hold the tar stream of <source-dir> in order, and
# <prefix>-manifest holds mshv-manifest.sha256 (every file) and mshv-tree.txt (every folder and symbolic link).
# Progress goes to stderr. Stdout gets only the asset ids, one per line: the parts in order, then the manifest.
# Exit status: 0 done, 2 bad arguments or no key, 3 not enough free space, 1 anything else.
set -euo pipefail

usage='Usage: pack_workspace.sh <source-dir> <meshive-workspace> <asset-name-prefix> [part-size, default 20G [skip-path ...]]'
gib=1073741824
work=''
ids=''

say() {
  printf '%s\n' "$*" >&2
}

die() {
  local status=$1
  shift
  say "Error: $*"
  exit "$status"
}

human() {
  awk -v b="$1" 'BEGIN { if (b >= 1073741824) printf "%.1f GiB", int(b * 10 / 1073741824) / 10; else printf "%d MiB", b / 1048576 }'
}

part_bytes() {
  local value=$1 number unit
  case $value in
    *[kK]) number=${value%?} unit=1024 ;;
    *[mM]) number=${value%?} unit=1048576 ;;
    *[gG]) number=${value%?} unit=$gib ;;
    *) number=$value unit=1 ;;
  esac
  case $number in
    '' | 0* | *[!0-9]*) return 1 ;;
  esac
  [ "${#number}" -le 12 ] || return 1
  [ "$number" -le "$((500 * gib / unit))" ] || return 1
  [ "$((number * unit))" -ge 1048576 ] || return 1
  echo "$((number * unit))"
}

cleanup() {
  local status=$? uploaded=''
  if [ "$status" -ne 0 ] && [ -n "$ids" ] && [ -s "$ids" ]; then
    uploaded=$(cat "$ids")
  fi
  if [ -n "$work" ]; then
    rm -rf -- "$work"
  fi
  work=''
  ids=''
  if [ -n "$uploaded" ]; then
    say "These assets were uploaded before the failure and are billed for storage until they are deleted:" || true
    printf '%s\n' "$uploaded" >&2 || true
  fi
}

main() {
  if [ "$#" -lt 3 ]; then
    die 2 "$usage"
  fi
  local src=$1 workspace=$2 prefix=$3 size=${4:-20G}
  local part src_abs work_abs avail_kib avail need one what fit advice used_kib parts py pip_target='' manifest_id filter tool
  local skip
  shift $(($# < 4 ? $# : 4))

  part=$(part_bytes "$size") || die 2 "Part size '$size' is not a size from 1M to 500G, such as 20G or 500M."
  [ -d "$src" ] || die 2 "Source folder '$src' does not exist."
  case $prefix in
    '' | [._-]* | *[!A-Za-z0-9._-]*)
      die 2 "Asset name prefix '$prefix' may use only letters, digits, '.', '_' and '-', starting with a letter or digit." ;;
  esac
  [ "${#prefix}" -le 64 ] || die 2 "Asset name prefix '$prefix' is longer than 64 characters."
  case $workspace in
    '' | *[[:space:]]*) die 2 "Workspace '$workspace' is not a workspace id." ;;
  esac
  for tool in tar find sort xargs sha256sum split df du awk mktemp python3; do
    command -v "$tool" >/dev/null 2>&1 || die 1 "'$tool' is not installed here. Nothing was uploaded."
  done
  python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' ||
    die 1 "The meshive CLI needs Python 3.10 or newer; python3 here is $(python3 -V 2>&1). Nothing was uploaded."

  src_abs=$(cd "$src" && pwd -P)
  [ "$src_abs" != / ] || die 2 "Refusing to pack /: name the folder that holds the data."
  work=$(mktemp -d "${TMPDIR:-/tmp}/mshv.XXXXXX") || die 1 "Could not create a folder under ${TMPDIR:-/tmp}."
  ids=$work/ids
  work_abs=$(cd "$work" && pwd -P)
  case $work_abs/ in
    "$src_abs"/*) die 2 "The temporary folder $work_abs is inside $src_abs. Set TMPDIR to a folder outside it." ;;
  esac
  : >"$work/skip"
  for skip in "$@"; do
    skip=${skip#./}
    skip=${skip%/}
    case /$skip/ in
      // | //* | */../* | */./*) die 2 "Skip path '$skip' must be a path inside $src_abs, such as hf or models/x.safetensors." ;;
    esac
    [ -e "$src_abs/$skip" ] || [ -L "$src_abs/$skip" ] || die 2 "Skip path '$skip' does not exist under $src_abs."
    printf './%s\n' "$skip" >>"$work/skip"
  done
  printf 'x' | SHELL=/bin/sh split -b 1 --filter='cat >/dev/null' - "$work/probe-" >/dev/null 2>&1 ||
    die 1 "This needs GNU split with --filter (GNU coreutils), which is not here. Nothing was uploaded."
  find "$work" -maxdepth 0 -printf '' >/dev/null 2>&1 ||
    die 1 "This needs GNU find (-printf), which is not here. Nothing was uploaded."

  avail_kib=$(df -Pk "$work" | awk 'NR == 2 { print $4 }')
  case $avail_kib in
    '' | *[!0-9]*) die 1 "Could not read the free space of $work_abs." ;;
  esac
  avail=$((avail_kib * 1024))
  used_kib=$(du -sk "$src_abs" | awk '{ print $1 }') || die 1 "Could not read every folder under $src_abs."
  # Only one part is on disk at a time, and never more than the whole stream.
  # ponytail: du counts disk blocks, not tar headers or sparse files; the 1 GiB margin covers them.
  one=$part what="a $size part"
  if [ "$((used_kib * 1024))" -lt "$part" ]; then
    one=$((used_kib * 1024)) what="the data, $(human "$((used_kib * 1024))"),"
  fi
  need=$((one + gib))
  if [ "$avail" -lt "$need" ]; then
    fit=$(((avail - gib) / gib))
    if [ "$avail" -ge "$gib" ] && [ "$fit" -ge 1 ]; then
      advice="The largest part size that fits is ${fit}G: rerun with part size ${fit}G, or set TMPDIR to a folder on another disk outside $src_abs."
    else
      advice="Even a 1G part doesn't fit here: set TMPDIR to a folder on another disk outside $src_abs."
    fi
    die 3 "Not enough free space for one part in $work_abs: $(human "$avail") free, $(human "$need") needed" \
      "($what plus 1 GiB). Nothing was uploaded. $advice"
  fi
  parts=$((used_kib * 1024 / part + 1))
  [ "$parts" -le 900 ] || die 2 "About $parts parts of $size would be needed; one run makes at most 900. Use a larger part size."
  say "Source $src_abs: $(human "$((used_kib * 1024))") on disk, about $parts part(s) of $(human "$part")."
  say "Temporary folder $work_abs: $(human "$avail") free."

  if [ -z "${MESHIVE_API_KEY:-}" ]; then
    if ! (: </dev/tty) 2>/dev/null; then
      die 2 "MESHIVE_API_KEY is not set and there is no terminal to ask for it on. Nothing was uploaded."
    fi
    IFS= read -rs -p 'Meshive API key (input hidden): ' MESHIVE_API_KEY </dev/tty || true
    say ''
    [ -n "${MESHIVE_API_KEY:-}" ] || die 2 "No key was entered. Nothing was uploaded."
  fi
  export MESHIVE_API_KEY

  say "Installing the meshive CLI in $work_abs ..."
  if env -u MESHIVE_API_KEY python3 -m venv "$work/venv" >/dev/null 2>&1 &&
    env -u MESHIVE_API_KEY "$work/venv/bin/python" -m pip --version >/dev/null 2>&1; then
    py=$work/venv/bin/python
  else
    rm -rf -- "$work/venv"
    env -u MESHIVE_API_KEY python3 -m pip --version >/dev/null 2>&1 ||
      die 1 "python3 here has neither venv nor pip, so the meshive CLI can't be installed without changing this machine. Nothing was uploaded."
    py=python3
    pip_target=$work/lib
  fi
  if [ -n "$pip_target" ]; then
    env -u MESHIVE_API_KEY python3 -m pip install -q --no-cache-dir --disable-pip-version-check --target "$pip_target" meshive >&2 ||
      die 1 "Installing the meshive CLI failed (see above). Nothing was uploaded."
    export PYTHONPATH="$pip_target${PYTHONPATH:+:$PYTHONPATH}"
  else
    env -u MESHIVE_API_KEY "$py" -m pip install -q --no-cache-dir --disable-pip-version-check meshive >&2 ||
      die 1 "Installing the meshive CLI failed (see above). Nothing was uploaded."
  fi
  "$py" -m meshive workspace "$workspace" -o name >/dev/null ||
    die 1 "The key can't open workspace '$workspace' (see the error above). Nothing was uploaded."

  say "Writing the manifest; this reads every file once ..."
  mkdir "$work/manifest"
  (cd "$src_abs" && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum) \
    >"$work/all.sha256" || die 1 "Could not read every file under $src_abs. Nothing was uploaded."
  (cd "$src_abs" && find . \( -type d -printf 'd %p\n' \) -o \( -type l -printf 'l %p -> %l\n' \) | LC_ALL=C sort) \
    >"$work/all-tree.txt" || die 1 "Could not list the folders under $src_abs. Nothing was uploaded."
  # Split the lists by the skip paths: a line belongs to one when its path is that path or lies under it.
  python3 - "$work" <<'PY' || die 1 "Could not split the manifest by the skip paths. Nothing was uploaded."
import sys
work = sys.argv[1]
skips = [s for s in open(f"{work}/skip", encoding="utf-8", errors="surrogateescape").read().split("\n") if s]
def skipped(path):
    return any(path == s or path.startswith(s + "/") for s in skips)
def split(src, kept, left, path_of):
    with open(src, encoding="utf-8", errors="surrogateescape") as lines, \
            open(kept, "w", encoding="utf-8", errors="surrogateescape") as k, \
            open(left, "w", encoding="utf-8", errors="surrogateescape") as s:
        for line in lines:
            (s if skipped(path_of(line.rstrip("\n"))) else k).write(line)
split(f"{work}/all.sha256", f"{work}/manifest/mshv-manifest.sha256", f"{work}/manifest/mshv-skipped.sha256",
      lambda line: line.lstrip("\\")[66:])
split(f"{work}/all-tree.txt", f"{work}/manifest/mshv-tree.txt", f"{work}/skipped-tree.txt",
      lambda line: line[2:].split(" -> ", 1)[0] if line.startswith("l ") else line[2:])
PY
  rm -f -- "$work/all.sha256" "$work/all-tree.txt" "$work/skipped-tree.txt"
  [ -s "$work/manifest/mshv-skipped.sha256" ] || rm -f -- "$work/manifest/mshv-skipped.sha256"
  [ -s "$work/manifest/mshv-manifest.sha256" ] || die 1 "$src_abs has no files to move. Nothing was uploaded."
  say "Manifest: $(wc -l <"$work/manifest/mshv-manifest.sha256" | tr -d ' ') file(s)," \
    "$(awk '/^d /{d++} /^l /{l++} END {printf "%d folder(s), %d symbolic link(s)", d, l}' "$work/manifest/mshv-tree.txt")."
  if [ -s "$work/skip" ]; then
    say "Skipped, to be downloaded again on Meshive: $(wc -l <"$work/skip" | tr -d ' ') path(s)," \
      "$(cat -- "$work/manifest/mshv-skipped.sha256" 2>/dev/null | wc -l | tr -d ' ') file(s); their checksums are in mshv-skipped.sha256."
  fi

  : >"$ids"
  export MSHV_PY=$py MSHV_WS=$workspace MSHV_PREFIX=$prefix MSHV_IDS=$ids
  # shellcheck disable=SC2016
  filter='trap "" PIPE
    cat > "$FILE" &&
    asset=$("$MSHV_PY" -m meshive asset-upload "$MSHV_WS" "$FILE" --name "$MSHV_PREFIX-${FILE##*/}" --type dataset -o name < /dev/null) &&
    [ -n "$asset" ] && printf "%s\n" "$asset" >> "$MSHV_IDS" && rm -f "$FILE" &&
    printf "Uploaded %s as %s\n" "$MSHV_PREFIX-${FILE##*/}" "$asset" | cat >&2'
  say "Packing and uploading one part at a time ..."
  tar -C "$src_abs" --anchored --no-wildcards --exclude-from="$work/skip" -cf - . |
    SHELL=/bin/sh split -b "$part" -d -a 3 --filter="$filter" - "$work/part-" ||
    die 1 "Packing or uploading stopped (see above)."

  manifest_id=$("$py" -m meshive asset-upload "$workspace" "$work/manifest" --name "$prefix-manifest" --type dataset -o name) ||
    die 1 "Uploading the manifest failed (see above)."
  [ -n "$manifest_id" ] || die 1 "The upload of the manifest returned no asset id."
  printf '%s\n' "$manifest_id" >>"$ids"
  say "Uploaded $prefix-manifest as $manifest_id."
  say "Done. Asset ids, the parts in order and then the manifest:"
  cat "$ids"
  cleanup
}

trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 141' PIPE
main "$@" </dev/null
