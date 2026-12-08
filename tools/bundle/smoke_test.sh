#!/usr/bin/env bash
# Copyright (c) 2002-present, OpenMS Inc. -- EKU Tuebingen, ETH Zurich, and FU Berlin
# SPDX-License-Identifier: BSD-3-Clause
#
# --------------------------------------------------------------------------
# $Maintainer: Timo Sachsenberg $
# $Authors: Timo Sachsenberg $
# --------------------------------------------------------------------------
#
# Runs a tool of each component of an installed bundle (Windows or macOS): FileInfo of the
# core, TOPPView of the GUI, MetaProSIP. A tool that does not start (missing library, tool
# registry that does not list it, ...) fails the test, and so does a component this script
# knows no tool of (a new add-on needs one here).
#
#   smoke_test.sh <prefix> <component>...
#     <prefix>     the folder of the OpenMS installation
#     <component>  the components in the bundle (manifest names, e.g. from
#                  jq -r '.installers[].component' <info.json of bundle.py resolve>)
set -euo pipefail

if [[ $# -lt 2 ]]; then
  echo "Usage: $0 <prefix> <component>..." >&2
  exit 2
fi
prefix=$1
shift
export QT_QPA_PLATFORM=offscreen

# the executable of a tool: bin/<tool>(.exe), or on macOS the app bundle of a GUI
# application in the root of the installation
exe() {
  local candidate
  for candidate in "$prefix/$1.app/Contents/MacOS/$1" "$prefix/bin/$1.exe" "$prefix/bin/$1"; do
    if [[ -f "$candidate" ]]; then
      echo "$candidate"
      return
    fi
  done
  echo >&2 "ERROR: $1 is not installed in $prefix"
  ls -l "$prefix" "$prefix/bin" >&2 || true
  return 1
}

run() {
  local path
  path=$(exe "$1")
  echo "=== $path --help"
  "$path" --help >/dev/null
}

for component in "$@"; do
  case "$component" in
    OpenMS) run FileInfo ;;
    OpenMS-TOPP-GUI) run TOPPView; run ExecutePipeline ;;
    OpenMS-MetaProSIP) run MetaProSIP ;;
    *)
      echo >&2 "ERROR: smoke_test.sh knows no tool of $component: add one (README.md, Adding an add-on)"
      exit 1
      ;;
  esac
done
echo "The tools of $* start in $prefix."
