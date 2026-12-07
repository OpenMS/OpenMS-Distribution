#!/usr/bin/env bash
# Copyright (c) 2002-present, OpenMS Inc. -- EKU Tuebingen, ETH Zurich, and FU Berlin
# SPDX-License-Identifier: BSD-3-Clause
#
# --------------------------------------------------------------------------
# $Maintainer: Timo Sachsenberg $
# $Authors: Timo Sachsenberg $
# --------------------------------------------------------------------------
#
# Checks out src/tests/topp of OpenMS-MetaProSIP (the inputs, reference files and
# FuzzyDiff.ini of its TOPP tests) at the commit the packaged tool was built from, as
# build-info.json records it: the pinned commit of a source build, or the tool commit of
# a payload (CI artifact or archive server).
#
#   fetch_fixtures.sh <build-info.json> <destination>
set -euo pipefail

if [[ $# -ne 2 ]]; then
  echo "Usage: $0 <build-info.json> <destination>" >&2
  exit 2
fi

read -r repository commit < <(python3 - "$1" <<'EOF'
import json, sys
info = json.load(open(sys.argv[1]))
comps = [c for c in info["components"] if c["name"] == "OpenMS-MetaProSIP"]
if len(comps) != 1:
    sys.exit("ERROR: build-info.json has no component OpenMS-MetaProSIP")
c = comps[0]
if c["mode"] == "source":
    repository, commit = c["repository"], c["commit"]
elif c["mode"] in ("artifact", "payload"):
    # the repository and commit the payload was built from (recorded in its metadata)
    tool = c.get("tool") or {}
    repository = "https://github.com/" + (c.get("repository") or tool.get("repository", "")) + ".git"
    commit = tool.get("commit", "")
else:
    sys.exit(f"ERROR: unexpected mode {c['mode']} of OpenMS-MetaProSIP")
if not commit:
    sys.exit("ERROR: build-info.json records no commit of OpenMS-MetaProSIP")
print(repository, commit)
EOF
)

echo "Fixtures of $repository at $commit"
rm -rf "$2"
git init -q "$2"
git -C "$2" remote add origin "$repository"
git -C "$2" sparse-checkout set src/tests/topp
git -C "$2" fetch -q --depth 1 --filter=blob:none origin "$commit"
git -C "$2" checkout -q FETCH_HEAD
ls "$2/src/tests/topp/MetaProSIP_1_output_1.csv" "$2/src/tests/topp/FuzzyDiff.ini" >/dev/null
