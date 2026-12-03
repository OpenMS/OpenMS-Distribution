#!/usr/bin/env bash
# Copyright (c) 2002-present, OpenMS Inc. -- EKU Tuebingen, ETH Zurich, and FU Berlin
# SPDX-License-Identifier: BSD-3-Clause
#
# --------------------------------------------------------------------------
# $Maintainer: Timo Sachsenberg $
# $Authors: Timo Sachsenberg $
# --------------------------------------------------------------------------
#
# Installs the distribution DEB into a clean Ubuntu container and checks MetaProSIP as a
# user gets it: run as root inside the container (.github/workflows/build.yml).
#
#   /artifacts/*.deb   the distribution DEB (exactly one), read-only
#   /fixtures          src/tests/topp of OpenMS-MetaProSIP at the commit the shipped tool
#                      was built from (inputs, reference files, FuzzyDiff.ini), read-only
#
# Environment:
#   OLD_DEB=<file>     upgrade test: install this older OpenMS package first (one that
#                      contains MetaProSIP itself, e.g. openms 3.6.0) and check that the
#                      distribution DEB replaces it and owns the files afterwards
#   SKIP_INSTALL=1     the DEB is installed already (the runtime image): only check it
#
# The executables are located through the package database (dpkg-query -L), and the run
# uses the same inputs, reference files and FuzzyDiff tolerances as TOPP test 1 of
# OpenMS-MetaProSIP, in a clean environment (no OPENMS_* variables, no LD_LIBRARY_PATH).
set -euo pipefail
shopt -s nullglob

fail() {
  echo "ERROR: $*" >&2
  exit 1
}

export DEBIAN_FRONTEND=noninteractive

if [[ "${SKIP_INSTALL:-}" == "1" ]]; then
  package=$(dpkg-query -S /usr/bin/MetaProSIP | cut -d: -f1)
else
  debs=(/artifacts/*.deb)
  [[ ${#debs[@]} -eq 1 ]] || fail "expected exactly one DEB in /artifacts, found ${#debs[@]}"
  package=$(dpkg-deb -f "${debs[0]}" Package)
  apt-get update -qq

  if [[ -n "${OLD_DEB:-}" ]]; then
    old_package=$(dpkg-deb -f "$OLD_DEB" Package)
    apt-get install -y -qq "$OLD_DEB"
    owner=$(dpkg-query -S /usr/bin/MetaProSIP | cut -d: -f1)
    [[ "$owner" == "$old_package" ]] || fail "/usr/bin/MetaProSIP belongs to '$owner', expected the old package '$old_package'"
    echo "Installed $old_package $(dpkg-query -W -f '${Version}' "$old_package"), which contains MetaProSIP."
  fi

  apt-get install -y -qq "${debs[0]}"

  if [[ -n "${OLD_DEB:-}" ]]; then
    if dpkg-query -W -f '${Status}' "$old_package" 2>/dev/null | grep -q 'install ok installed'; then
      fail "the old package $old_package is still installed next to $package"
    fi
    echo "$package replaced $old_package."
  fi
fi

installed=$(dpkg-query -L "$package")
tool=$(awk '/\/bin\/MetaProSIP$/ { print }' <<<"$installed")
diff_tool=$(awk '/\/bin\/FuzzyDiff$/ { print }' <<<"$installed")
registry=$(awk '/\/share\/OpenMS\/TOOLS\/MetaProSIP\.tsv$/ { print }' <<<"$installed")
[[ -x "$tool" && -x "$diff_tool" && -f "$registry" ]] \
  || fail "$package does not install bin/MetaProSIP, bin/FuzzyDiff and share/OpenMS/TOOLS/MetaProSIP.tsv"
for f in "$tool" "$diff_tool" "$registry"; do
  owner=$(dpkg-query -S "$f" | cut -d: -f1)
  [[ "$owner" == "$package" ]] || fail "$f belongs to '$owner', expected '$package'"
done
awk -F '\t' '$1 == "MetaProSIP" { hits++ } END { exit (hits != 1) }' "$(dirname "$registry")"/*.tsv \
  || fail "MetaProSIP is not registered exactly once in $(dirname "$registry")"

unset OPENMS_DATA_PATH OPENMS_TOOL_REGISTRY_PATH OPENMS_TTD_INTERNAL_PATH LD_LIBRARY_PATH
cd "$(mktemp -d)"
"$tool" -test \
  -in_mzML /fixtures/MetaProSIP_1_input.mzML \
  -in_fasta /fixtures/MetaProSIP_1_input.fasta \
  -in_featureXML /fixtures/MetaProSIP_1_input.featureXML \
  -out_csv group.csv -out_peptide_centric_csv peptide.csv
"$diff_tool" -test -ini /fixtures/FuzzyDiff.ini \
  -in1 group.csv -in2 /fixtures/MetaProSIP_1_output_1.csv
"$diff_tool" -test -ini /fixtures/FuzzyDiff.ini \
  -in1 peptide.csv -in2 /fixtures/MetaProSIP_1_output_2.csv

echo "PASS: $package $(dpkg-query -W -f '${Version}' "$package"): MetaProSIP reproduces both reference CSVs."
