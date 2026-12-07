#!/usr/bin/env python3
# Copyright (c) 2002-present, OpenMS Inc. -- EKU Tuebingen, ETH Zurich, and FU Berlin
# SPDX-License-Identifier: BSD-3-Clause
#
# --------------------------------------------------------------------------
# $Maintainer: Timo Sachsenberg $
# $Authors: Timo Sachsenberg $
# --------------------------------------------------------------------------
"""Fetches the components of a distribution manifest for the superbuild.

  fetch_components.py --manifest manifest.json --dest _src [--install-deps]

Per component (see README.md, Manifest):
  source     cloned at its pinned commit into <dest>/<name>, checked out as a local branch
             named after its ref (the full version string of OpenMS is made from the branch
             name); the core also gets the submodules vcpkg and THIRDPARTY (the third-party
             tools of the release configuration). --install-deps runs the component's
             tools/ci/deps-ubuntu.sh (for an add-on with a doc_target with the
             documentation dependencies).
  published  (core) the SDK and the DEB installer of an OpenMS nightly or release from
             archive.openms.de, which must come from one build: same version and the same
             GNU build IDs of libOpenMS/libOpenMS_CLI in both.
  artifact   (add-on) the runtime payload of a CI run of the add-on (gh run download), checked
             against the sha256 pinned in the manifest.
  payload    (add-on) the runtime payload the add-on published on the archive server (its
             <url> and the metadata next to it), for the architecture of this machine, checked
             against the sha256 pinned in the manifest.

Writes
  <dest>/cmake-args.txt     one -D argument per line for configuring the superbuild
  <dest>/components.json    what was fetched (commits, versions, checksums), for build-info.json
"""

import argparse
import hashlib
import html.parser
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request

ARCHIVE = os.environ.get("OPENMS_ARCHIVE_URL", "https://archive.openms.de/openms/OpenMSInstaller")


def log(msg):
    print(msg, flush=True)


def run(cmd, cwd=None, capture=False):
    log("+ " + " ".join(cmd))
    r = subprocess.run(cmd, cwd=cwd, check=True, text=True, capture_output=capture)
    return r.stdout if capture else None


def c_identifier(name):
    """The id CMake's string(MAKE_C_IDENTIFIER) makes of a component name."""
    ident = re.sub(r"[^A-Za-z0-9_]", "_", name)
    return "_" + ident if ident[:1].isdigit() else ident


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def build_id(path):
    out = run(["readelf", "-n", path], capture=True)
    m = re.search(r"Build ID:\s*([0-9a-f]+)", out)
    return m.group(1) if m else None


def deb_arch():
    return {"x86_64": "x86_64", "aarch64": "aarch64", "arm64": "aarch64"}[platform.machine()]


# --------------------------------------------------------------------------- source
def fetch_source(comp, dest, install_deps):
    path = os.path.join(dest, comp["name"])
    commit, ref = comp["commit"], comp["ref"]
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        sys.exit(f"ERROR: {comp['name']}: 'commit' must be a full 40-character SHA, is '{commit}'")
    if not os.path.isdir(os.path.join(path, ".git")):
        os.makedirs(path, exist_ok=True)
        run(["git", "init", "-q"], cwd=path)
        run(["git", "remote", "add", "origin", comp["repository"]], cwd=path)
    run(["git", "fetch", "-q", "--depth", "1", "origin", commit], cwd=path)
    # a local branch named after the ref, at the pinned commit
    run(["git", "checkout", "-q", "-B", ref, commit], cwd=path)
    head = run(["git", "rev-parse", "HEAD"], cwd=path, capture=True).strip()
    if head != commit:
        sys.exit(f"ERROR: {comp['name']}: checked out {head}, expected {commit}")
    if comp["kind"] == "core":
        # the vcpkg registry of OpenMS (its history is needed for the version overrides) and
        # the third-party tools the release configuration packages (DIST_CORE_CONFIG)
        run(["git", "submodule", "update", "--init", "vcpkg", "THIRDPARTY"], cwd=path)
    if install_deps:
        script = os.path.join(path, "tools", "ci", "deps-ubuntu.sh")
        if os.path.exists(script):
            if comp["kind"] == "core":
                flags = ["--skip-gui-deps"]
            else:
                flags = [] if comp.get("doc_target") else ["--skip-doc-deps"]
            run(["bash", script] + flags)
    return [f"-DDIST_SOURCE_DIR_{c_identifier(comp['name'])}={os.path.abspath(path)}"], {
        "mode": "source",
        "repository": comp["repository"],
        "ref": ref,
        "commit": commit,
    }


# --------------------------------------------------------------------------- published
class _Links(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.links += [v for k, v in attrs if k == "href" and v]


def listing(url):
    with urllib.request.urlopen(url, timeout=60) as r:
        p = _Links()
        p.feed(r.read().decode("utf-8", "replace"))
    return [l.rstrip("/") for l in p.links if not l.startswith(("?", "/", "..", "http"))]


def download(url, path):
    log(f"downloading {url}")
    with urllib.request.urlopen(url, timeout=600) as r, open(path, "wb") as f:
        shutil.copyfileobj(r, f)


def resolve_published(channel, version):
    """The archive folder and the SDK and installer file names of a nightly or release.
    'latest': the newest folder that has both."""
    arch = deb_arch()
    base = f"{ARCHIVE}/{channel}"
    folders = [version] if version != "latest" else sorted(
        (f for f in listing(base + "/") if re.fullmatch(r"[0-9][0-9.]*", f)),
        key=lambda v: [int(x) for x in v.split(".")], reverse=True)
    for folder in folders:
        files = listing(f"{base}/{folder}/")
        sdk = f"OpenMS-SDK-{folder}-Linux-{arch}.tar.gz"
        debs = [f for f in files if re.fullmatch(rf"OpenMS-[0-9][^/]*-Debian-Linux-{arch}\.deb", f)]
        if sdk in files and len(debs) == 1:
            return folder, f"{base}/{folder}/{sdk}", f"{base}/{folder}/{debs[0]}"
        if version != "latest":
            sys.exit(f"ERROR: {base}/{folder} has no SDK {sdk} and exactly one OpenMS installer: {files}")
    sys.exit(f"ERROR: no folder of {base} has an SDK and an installer for Linux-{arch}")


def fetch_published(comp, dest):
    pub = comp["published"]
    folder, sdk_url, deb_url = resolve_published(pub["channel"], pub.get("version", "latest"))
    core_dir = os.path.join(dest, comp["name"] + "-published")
    shutil.rmtree(core_dir, ignore_errors=True)
    os.makedirs(core_dir)
    sdk_tar = os.path.join(core_dir, os.path.basename(sdk_url))
    deb = os.path.join(core_dir, os.path.basename(deb_url))
    download(sdk_url, sdk_tar)
    download(deb_url, deb)
    with tarfile.open(sdk_tar) as t:
        t.extractall(core_dir, filter="data") if hasattr(tarfile, "data_filter") else t.extractall(core_dir)
    sdk_dirs = [d for d in os.listdir(core_dir) if os.path.isdir(os.path.join(core_dir, d)) and d.startswith("OpenMS-SDK-")]
    if len(sdk_dirs) != 1:
        sys.exit(f"ERROR: the SDK {sdk_tar} did not unpack into one OpenMS-SDK-* folder: {sdk_dirs}")
    sdk_dir = os.path.join(core_dir, sdk_dirs[0])

    # SDK and installer must come from one build of OpenMS
    config = os.path.join(sdk_dir, "lib", "cmake", "OpenMS", "OpenMSConfig.cmake")
    m = re.search(r'set\(OpenMS_VERSION_FULLSTRING "([^"]+)"\)', open(config).read())
    if not m:
        sys.exit(f"ERROR: {config} names no OpenMS_VERSION_FULLSTRING")
    fullstring = m.group(1)
    deb_version = run(["dpkg-deb", "-f", deb, "Version"], capture=True).strip()
    expected_deb_version = re.sub(r"[^A-Za-z0-9.+~]", ".", re.sub(r"-pre-", "~", fullstring, count=1))
    if deb_version != expected_deb_version:
        sys.exit(f"ERROR: the installer ({deb_version}) and the SDK ({fullstring}) are not from one build")
    deb_tree = os.path.join(core_dir, "deb")
    run(["dpkg-deb", "-x", deb, deb_tree])
    build_ids = {}
    for lib in ("libOpenMS.so", "libOpenMS_CLI.so"):
        ids = {where: build_id(os.path.realpath(os.path.join(root, "lib", lib)))
               for where, root in (("sdk", sdk_dir), ("deb", os.path.join(deb_tree, "usr")))}
        if not ids["sdk"] or ids["sdk"] != ids["deb"]:
            sys.exit(f"ERROR: {lib} of the SDK ({ids['sdk']}) and of the installer ({ids['deb']}) differ: not one build")
        build_ids["lib/" + lib] = ids["sdk"]
    shutil.rmtree(deb_tree)
    log(f"OpenMS {fullstring} ({pub['channel']} {folder}): SDK and installer from one build")
    return [f"-DDIST_CORE_SDK_DIR={sdk_dir}", f"-DDIST_CORE_DEB={deb}"], {
        "mode": "published",
        "channel": pub["channel"],
        "version": folder,
        "version_fullstring": fullstring,
        "sdk": {"url": sdk_url, "sha256": sha256(sdk_tar)},
        "deb": {"url": deb_url, "sha256": sha256(deb), "version": deb_version},
        "build_ids": build_ids,
    }


# --------------------------------------------------------------------------- artifact
def fetch_artifact(comp, dest):
    art = comp["artifact"]
    out = os.path.join(dest, comp["name"] + "-artifact")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    try:
        run(["gh", "run", "download", str(art["run_id"]), "--repo", art["repository"], "--name", art["name"], "--dir", out])
    except subprocess.CalledProcessError:
        # Downloading an artifact of another repository needs a token with Actions read
        # access to that repository; the GITHUB_TOKEN of a workflow covers its own one only.
        sys.exit(f"ERROR: {comp['name']}: cannot download the artifact {art['name']} of run {art['run_id']} of "
                 f"{art['repository']}. It may have expired (artifacts are kept for a limited time), or the "
                 f"token (GH_TOKEN) has no Actions read access to {art['repository']}: in the CI of "
                 f"OpenMS-Distribution, set the secret DIST_ARTIFACT_TOKEN.")
    payloads = [f for f in os.listdir(out) if f.endswith("-payload.tar.gz")]
    metas = [f for f in os.listdir(out) if f.endswith("-payload.json")]
    if len(payloads) != 1 or len(metas) != 1:
        sys.exit(f"ERROR: the artifact {art['name']} of run {art['run_id']} holds no single payload: {os.listdir(out)}")
    actual = sha256(os.path.join(out, payloads[0]))
    if actual != art["sha256"]:
        sys.exit(f"ERROR: {comp['name']}: the payload has sha256 {actual}, the manifest pins {art['sha256']}")
    meta = json.load(open(os.path.join(out, metas[0])))
    return [f"-DDIST_ARTIFACT_DIR_{c_identifier(comp['name'])}={os.path.abspath(out)}"], {
        "mode": "artifact",
        "repository": art["repository"],
        "run_id": art["run_id"],
        "artifact_name": art["name"],
        "sha256": actual,
        "tool": meta.get("tool"),
        "core": meta.get("core"),
        "producer_run": meta.get("run"),
    }


# --------------------------------------------------------------------------- payload
def fetch_payload(comp, dest):
    arch = deb_arch()
    pins = comp["payload"]
    if arch not in pins:
        sys.exit(f"ERROR: {comp['name']}: the manifest pins no payload for {arch} (has: {', '.join(sorted(pins))})")
    pin = pins[arch]
    url = pin["url"]
    suffix = "-payload.tar.gz"
    if not url.startswith("https://") or not url.endswith(suffix):
        sys.exit(f"ERROR: {comp['name']}: the payload url must be https://...{suffix}, is '{url}'")
    if not re.fullmatch(r"[0-9a-f]{64}", pin["sha256"]):
        sys.exit(f"ERROR: {comp['name']}: 'sha256' must be the 64 hex digits of the tarball, is '{pin['sha256']}'")
    meta_url = url[: -len(suffix)] + "-payload.json"
    out = os.path.join(dest, comp["name"] + "-payload")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    tarball = os.path.join(out, os.path.basename(url))
    download(url, tarball)
    actual = sha256(tarball)
    if actual != pin["sha256"]:
        sys.exit(f"ERROR: {comp['name']}: the payload {url} has sha256 {actual}, the manifest pins {pin['sha256']}")
    meta_file = os.path.join(out, os.path.basename(meta_url))
    download(meta_url, meta_file)
    meta = json.load(open(meta_file))
    # (cmake/stage_artifact.cmake checks the metadata in full: format, platform, the
    # checksum of the tarball, the core build IDs and the file inventory)
    return [f"-DDIST_ARTIFACT_DIR_{c_identifier(comp['name'])}={os.path.abspath(out)}"], {
        "mode": "payload",
        "url": url,
        "sha256": actual,
        "tool": meta.get("tool"),
        "core": meta.get("core"),
        "producer_run": meta.get("run"),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--manifest", default="manifest.json")
    ap.add_argument("--dest", default="_src")
    ap.add_argument("--install-deps", action="store_true")
    args = ap.parse_args()

    manifest = json.load(open(args.manifest))
    os.makedirs(args.dest, exist_ok=True)
    cmake_args, record = [f"-DDIST_MANIFEST={os.path.abspath(args.manifest)}"], {"version": manifest["version"], "components": []}
    for comp in manifest["components"]:
        if comp["kind"] == "core" and "published" in comp:
            a, r = fetch_published(comp, args.dest)
        elif comp["kind"] == "addon" and "artifact" in comp:
            a, r = fetch_artifact(comp, args.dest)
        elif comp["kind"] == "addon" and "payload" in comp:
            a, r = fetch_payload(comp, args.dest)
        else:
            a, r = fetch_source(comp, args.dest, args.install_deps)
        cmake_args += a
        ## the component's name and kind last: no record of a mode may replace them
        record["components"].append({**r, "name": comp["name"], "kind": comp["kind"]})
    with open(os.path.join(args.dest, "cmake-args.txt"), "w") as f:
        f.write("\n".join(cmake_args) + "\n")
    with open(os.path.join(args.dest, "components.json"), "w") as f:
        json.dump(record, f, indent=2)
        f.write("\n")
    log(json.dumps(record, indent=2))


if __name__ == "__main__":
    main()
