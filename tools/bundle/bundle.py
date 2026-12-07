#!/usr/bin/env python3
# Copyright (c) 2002-present, OpenMS Inc. -- EKU Tuebingen, ETH Zurich, and FU Berlin
# SPDX-License-Identifier: BSD-3-Clause
#
# --------------------------------------------------------------------------
# $Maintainer: Timo Sachsenberg $
# $Authors: Timo Sachsenberg $
# --------------------------------------------------------------------------
"""The combined Windows and macOS installers of OpenMS and its add-ons ("bundles").

A bundle is made from the installers the components publish in one folder of the archive
server (/OpenMSInstaller/<channel>/<folder>/): the OpenMS installer and the add-on installers
built against it, which install into its installation. They are taken as they are; the bundle
only runs them in order (Windows) or merges their packages into one product archive (macOS).
Which components and installers: the field "installer" of the manifest components (README.md,
Bundles).

  bundle.py resolve --manifest manifest.json --platform windows|macos --channel nightly
                    [--folder latest|<folder>] [--require-all] [--download <dir>] --out <json>
      Finds the folder (latest: the newest one with the OpenMS installer and, with
      --require-all, every add-on installer) and the installers in it, downloads them, and
      writes what was found. An add-on installer that is missing is left out with a warning,
      or is an error with --require-all (for a bundle that is published).
      With --download, each add-on installer is checked against its record
      (<installer>.json next to it, written by the add-on's release workflow): it must have
      been built against this OpenMS installer (its sha256), since a folder can hold a later
      build of OpenMS of the same day under the same name, and it must be the installer the
      record describes. One that is not is left out like a missing one. One without a record
      cannot be checked: a warning, or with --require-all left out.

  bundle.py nsis --info <json> --downloads <dir> --template bundle.nsi.in --out <bundle.nsi>
      Writes the NSIS script of the Windows bundle (compile it with makensis).

  bundle.py distribution --info <json> --expanded <dir> --out <Distribution>
      Writes the Distribution file of the macOS bundle from those of the installers, expanded
      with pkgutil --expand into <dir>/<installer file name>/ (see the bundle workflow).
"""

import argparse
import hashlib
import json
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET

ARCHIVE = "https://archive.openms.de/openms/OpenMSInstaller"
## the file name suffixes of the installers, after the full version string of the core
SUFFIX = {"windows": "-Win64.exe", "macos": "-macOS-Silicon.pkg"}
FOLDER_PATTERN = {"nightly": r"^\d{4}\.\d{2}\.\d{2}$", "release": r"^\d+\.\d+\.\d+$"}
## text that goes into the NSIS script and the Distribution file unescaped
SAFE_TEXT = re.compile(r"^[A-Za-z0-9 ,.;:()+/_-]*$")
SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]*$")


def fail(message):
    sys.exit(f"ERROR: {message}")


def warn(message):
    prefix = "::warning::" if os.environ.get("GITHUB_ACTIONS") == "true" else "WARNING: "
    print(prefix + message, file=sys.stderr)


def listing(url):
    """The file and folder names of a directory listing of the archive server."""
    with urllib.request.urlopen(url + "/", timeout=60) as response:
        text = response.read().decode("utf-8", "replace")
    names = re.findall(r'href="([^"?/][^"]*)"', text)
    return [n.rstrip("/") for n in names]


def download(url, target):
    """Downloads <url> to <target>; returns its sha256 and size."""
    digest = hashlib.sha256()
    with urllib.request.urlopen(url, timeout=600) as response, open(target, "wb") as out:
        while True:
            block = response.read(1 << 20)
            if not block:
                break
            digest.update(block)
            out.write(block)
    size = os.path.getsize(target)
    if size == 0:
        fail(f"{url} is empty")
    return digest.hexdigest(), size


def read_record(url):
    """The record of an add-on installer (format 1), or a reason why there is none to use."""
    try:
        with urllib.request.urlopen(url, timeout=60) as response:
            record = json.load(response)
        if record.get("format") != 1:
            return None, f"its record has format {record.get('format')!r}, not 1"
        core_sha256 = record["core"]["installer"]["sha256"]
        return {"file": record["installer"]["file"], "sha256": record["installer"]["sha256"],
                "core_file": record["core"]["installer"]["file"], "core_sha256": core_sha256}, None
    except (OSError, ValueError, KeyError, TypeError) as error:
        return None, f"its record could not be read ({error})"


def fetch_and_check(info, files, entries, require_all, directory):
    """Downloads the installers of <entries> into <directory> and checks each add-on installer
    against its record. Returns the entries that go into the bundle and the reasons for those
    that do not."""
    os.makedirs(directory, exist_ok=True)
    core = entries[0]
    print(f"Downloading {info['url']}/{core['file']}")
    core["sha256"], core["size"] = download(f"{info['url']}/{core['file']}",
                                            os.path.join(directory, core["file"]))
    kept, dropped = [core], []
    for e in entries[1:]:
        if e["file"] + ".json" in files:
            record, problem = read_record(f"{info['url']}/{e['file']}.json")
        else:
            record, problem = None, "it has no record of the OpenMS installer it was built against"
        if record is not None:
            if record["file"] != e["file"]:
                problem = f"its record is that of {record['file']}"
            elif record["core_sha256"] != core["sha256"]:
                problem = (f"it was built against another build of OpenMS ({record['core_file']} with "
                           f"sha256 {record['core_sha256']}, the folder has {core['sha256']})")
        if problem and (record is not None or require_all):
            dropped.append(f"{e['file']}: {problem}")
            continue
        print(f"Downloading {info['url']}/{e['file']}")
        target = os.path.join(directory, e["file"])
        e["sha256"], e["size"] = download(f"{info['url']}/{e['file']}", target)
        if record is not None and e["sha256"] != record["sha256"]:
            os.remove(target)
            dropped.append(f"{e['file']}: its sha256 {e['sha256']} is not the one of its record "
                           f"({record['sha256']}; an upload in progress?)")
            continue
        e["verified"] = record is not None
        if problem:
            warn(f"{e['file']}: {problem}; it is bundled without that check.")
        kept.append(e)
    return kept, dropped


def installer_components(manifest):
    """The components with an installer: the core first, then the add-ons in manifest order."""
    comps = [c for c in manifest["components"] if "installer" in c]
    cores = [c for c in comps if c["kind"] == "core"]
    if len(cores) != 1:
        fail("the manifest needs exactly one core with an 'installer'")
    result = []
    for c in cores + [c for c in comps if c["kind"] == "addon"]:
        inst = c["installer"]
        for key in ("prefix", "title"):
            if not isinstance(inst.get(key), str) or not inst[key]:
                fail(f"component {c['name']}: installer.{key} is missing")
        if not SAFE_NAME.match(inst["prefix"]):
            fail(f"component {c['name']}: installer.prefix '{inst['prefix']}' is no plain file name prefix")
        for key in ("title", "description"):
            if not SAFE_TEXT.match(inst.get(key, "")):
                fail(f"component {c['name']}: installer.{key} may only contain letters, digits, spaces and ,.;:()+/_-")
        result.append(c)
    return result


def core_fullstring(files, prefix, suffix):
    """The full version string of the core installer among <files>, or None. It starts with a
    digit, which tells 'OpenMS-3.7.0-...' from the add-on 'OpenMS-GUI-3.7.0-...'."""
    pattern = re.compile("^" + re.escape(prefix) + r"-(\d[^/]*)" + re.escape(suffix) + "$")
    found = [m.group(1) for m in map(pattern.match, files) if m]
    if len(found) > 1:
        fail(f"several installers {prefix}-<version>{suffix}: {found}")
    return found[0] if found else None


def cmd_resolve(args):
    manifest = json.load(open(args.manifest))
    comps = installer_components(manifest)
    suffix = SUFFIX[args.platform]
    channel_url = f"{ARCHIVE}/{args.channel}"
    if args.folder == "latest":
        pattern = FOLDER_PATTERN.get(args.channel, FOLDER_PATTERN["release"])
        folders = sorted((f for f in listing(channel_url) if re.match(pattern, f)),
                         key=lambda f: [int(x) for x in f.split(".")], reverse=True)[:10]
    else:
        folders = [args.folder]

    for folder in folders:
        files = listing(f"{channel_url}/{folder}")
        core = comps[0]["installer"]
        fullstring = core_fullstring(files, core["prefix"], suffix)
        if fullstring is None:
            continue
        entries, missing = [], []
        for c in comps:
            name = f"{c['installer']['prefix']}-{fullstring}{suffix}"
            if name in files:
                entries.append({"component": c["name"], "kind": c["kind"], "file": name,
                                "id": re.sub(r"[^A-Za-z0-9]", "_", c["installer"]["prefix"]),
                                "title": c["installer"]["title"],
                                "description": c["installer"].get("description", "")})
            else:
                missing.append(name)
        if missing and args.require_all:
            if args.folder != "latest":
                fail(f"{args.channel}/{folder} has no {', '.join(missing)}")
            continue
        info = {"channel": args.channel, "folder": folder, "fullstring": fullstring,
                "platform": args.platform, "url": f"{channel_url}/{folder}"}
        rejected = []
        if args.download:
            entries, rejected = fetch_and_check(info, files, entries, args.require_all, args.download)
            if rejected and args.require_all:
                for e in entries:
                    os.remove(os.path.join(args.download, e["file"]))
                if args.folder != "latest":
                    fail(f"{args.channel}/{folder}: " + "; ".join(rejected))
                warn(f"{args.channel}/{folder} is passed over: " + "; ".join(rejected))
                continue
        break
    else:
        fail(f"no folder of {channel_url} ({', '.join(folders) or 'none'}) has the installers")

    for name in missing:
        warn(f"{args.channel}/{folder} has no {name}; the bundle is made without it.")
    for reason in rejected:
        warn(f"{args.channel}/{folder}: {reason}; the bundle is made without it.")
    if not args.download:
        print("note: without --download, the add-on installers are not checked against their records")
    info.update({"installers": entries, "missing": missing + [r.split(":", 1)[0] for r in rejected]})
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(info, f, indent=2)
    print(json.dumps(info, indent=2))


def version_long(fullstring):
    m = re.match(r"^(\d+)\.(\d+)\.(\d+)", fullstring)
    if not m:
        fail(f"the version '{fullstring}' does not start with X.Y.Z")
    return ".".join(m.groups()) + ".0"


def cmd_nsis(args):
    info = json.load(open(args.info))
    if info["platform"] != "windows":
        fail("the installers are not the Windows ones")
    core, addons = info["installers"][0], info["installers"][1:]
    if core["kind"] != "core":
        fail("the first installer is not the one of the core")
    downloads = os.path.abspath(args.downloads)
    for e in info["installers"]:
        if not os.path.isfile(os.path.join(downloads, e["file"])):
            fail(f"{e['file']} is not in {downloads}")

    sections, descriptions = [], []
    for e in addons:
        sections.append(f'''Section "{e['title']}" SEC_{e['id']}
    SetOutPath $PLUGINSDIR
    File "${{DOWNLOADS}}\\{e['file']}"
    DetailPrint "Installing {e['title']} into $CoreDir ..."
    ClearErrors
    ExecWait '"$PLUGINSDIR\\{e['file']}" /S /allusers' $1
    ${{If}} ${{Errors}}
    ${{OrIf}} $1 != 0
        !insertmacro BundleFail "The installer of {e['title']} failed (exit code $1). OpenMS and the add-ons before it are installed."
    ${{EndIf}}
    Delete "$PLUGINSDIR\\{e['file']}"
SectionEnd
''')
        if e["description"]:
            descriptions.append(f'!insertmacro MUI_DESCRIPTION_TEXT ${{SEC_{e["id"]}}} "{e["description"]}"')

    values = {
        "VERSION": info["fullstring"],
        "VERSION_LONG": version_long(info["fullstring"]),
        "DOWNLOADS": downloads,
        "OUTFILE": os.path.abspath(args.outfile),
        "CORE_FILE": core["file"],
        "CORE_DESCRIPTION": core["description"],
        "ADDON_TITLES": ", ".join(e["title"] for e in addons) or "none",
        "ADDON_SECTIONS": "\n".join(sections),
        "ADDON_DESCRIPTIONS": "\n".join(descriptions),
    }
    text = open(args.template).read()
    for key, value in values.items():
        text = text.replace(f"@{key}@", value)
    left = re.findall(r"@[A-Z_]+@", text)
    if left:
        fail(f"unknown placeholders in {args.template}: {sorted(set(left))}")
    with open(args.out, "w") as f:
        f.write(text)
    print(f"Wrote {args.out}: OpenMS {info['fullstring']} with {values['ADDON_TITLES']}")


def cmd_distribution(args):
    """Merges the Distribution files: the core's, with the choices and package references of
    each add-on as a group of its own (its choice ids prefixed, so that they cannot collide
    with the core's), installed after the core. The volume checks and scripts of the add-ons
    (which require an installed core) are left out: the core is installed by the same run."""
    info = json.load(open(args.info))
    if info["platform"] != "macos":
        fail("the installers are not the macOS ones")
    core_entry, addons = info["installers"][0], info["installers"][1:]

    def load(entry):
        path = os.path.join(args.expanded, entry["file"], "Distribution")
        if not os.path.isfile(path):
            fail(f"{path} does not exist (pkgutil --expand the installer into {args.expanded}/{entry['file']})")
        return ET.parse(path)

    tree = load(core_entry)
    root = tree.getroot()
    outline = root.find("choices-outline")
    if outline is None:
        fail(f"the Distribution of {core_entry['file']} has no choices-outline")
    title = root.find("title")
    if title is not None:
        title.text = "OpenMS"
    ## the product of the bundle is not the core's
    for product in root.findall("product"):
        root.remove(product)
    ## the packages (the references with a file name) in the bundle
    packages = {r.get("id") for r in root.iter("pkg-ref") if (r.text or "").strip()}
    known_choices = {c.get("id") for c in root.findall("choice")}

    for entry in addons:
        addon = load(entry).getroot()
        prefix = entry["id"] + "_"
        choices = addon.findall("choice")
        rename = {c.get("id"): prefix + c.get("id") for c in choices}
        group_id = entry["id"]
        if group_id in known_choices or any(n in known_choices for n in rename.values()):
            fail(f"the choice ids of {entry['file']} collide with others")
        known_choices.update(rename.values())
        known_choices.add(group_id)

        def renamed(script):
            def sub(m):
                return f"choices['{rename.get(m.group(1), m.group(1))}']"
            return re.sub(r"choices\['([^']+)'\]", sub, script)

        group = ET.Element("choice", {"id": group_id, "title": entry["title"],
                                      "description": entry["description"],
                                      "start_selected": "true", "start_enabled": "true",
                                      "start_visible": "true"})
        line = ET.SubElement(outline, "line", {"choice": group_id})

        def copy_lines(source, target):
            for sub_line in source.findall("line"):
                new = ET.SubElement(target, "line", {"choice": rename[sub_line.get("choice")]})
                copy_lines(sub_line, new)

        addon_outline = addon.find("choices-outline")
        if addon_outline is None:
            fail(f"the Distribution of {entry['file']} has no choices-outline")
        copy_lines(addon_outline, line)
        root.append(group)
        for c in choices:
            c.set("id", rename[c.get("id")])
            for attr in ("selected", "enabled", "visible"):
                if c.get(attr):
                    c.set(attr, renamed(c.get(attr)))
            root.append(c)
        for ref in addon.findall("pkg-ref"):
            if (ref.text or "").strip():
                if ref.get("id") in packages:
                    fail(f"the package {ref.get('id')} of {entry['file']} is in the bundle already")
                packages.add(ref.get("id"))
            root.append(ref)

    ET.indent(tree, space="    ")
    tree.write(args.out, encoding="UTF-8", xml_declaration=True)
    print(f"Wrote {args.out}: {core_entry['file']} with {', '.join(e['file'] for e in addons) or 'no add-ons'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("resolve")
    p.add_argument("--manifest", required=True)
    p.add_argument("--platform", required=True, choices=sorted(SUFFIX))
    p.add_argument("--channel", required=True)
    p.add_argument("--folder", default="latest")
    p.add_argument("--require-all", action="store_true")
    p.add_argument("--download")
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_resolve)
    p = sub.add_parser("nsis")
    p.add_argument("--info", required=True)
    p.add_argument("--downloads", required=True)
    p.add_argument("--template", required=True)
    p.add_argument("--outfile", required=True, help="the bundle installer makensis writes")
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_nsis)
    p = sub.add_parser("distribution")
    p.add_argument("--info", required=True)
    p.add_argument("--expanded", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_distribution)
    args = parser.parse_args()
    if args.command == "resolve":
        if not re.match(r"^[a-z0-9]+$", args.channel):
            fail(f"unexpected channel '{args.channel}'")
        if not re.match(r"^[A-Za-z0-9][A-Za-z0-9._-]*$", args.folder):
            fail(f"unexpected folder '{args.folder}'")
    args.func(args)


if __name__ == "__main__":
    main()
