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

  bundle.py nsis --info <json> --downloads <dir> --template bundle.nsi.in --out <bundle.nsi>
      Writes the NSIS script of the Windows bundle (compile it with makensis).

  bundle.py distribution --info <json> --expanded <dir> --out <Distribution>
      Writes the Distribution file of the macOS bundle from those of the installers, expanded
      with pkgutil --expand into <dir>/<installer file name>/ (see the bundle workflow).
"""

import argparse
import json
import os
import re
import shutil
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
        break
    else:
        fail(f"no folder of {channel_url} ({', '.join(folders) or 'none'}) has the installers")

    for name in missing:
        warn(f"{args.channel}/{folder} has no {name}; the bundle is made without it.")
    info = {"channel": args.channel, "folder": folder, "fullstring": fullstring,
            "platform": args.platform, "url": f"{channel_url}/{folder}",
            "installers": entries, "missing": missing}
    if args.download:
        os.makedirs(args.download, exist_ok=True)
        for e in entries:
            target = os.path.join(args.download, e["file"])
            print(f"Downloading {info['url']}/{e['file']}")
            with urllib.request.urlopen(f"{info['url']}/{e['file']}", timeout=600) as response, \
                    open(target, "wb") as out:
                shutil.copyfileobj(response, out, 1 << 20)
            e["size"] = os.path.getsize(target)
            if e["size"] == 0:
                fail(f"{e['file']} is empty")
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
    ExecWait '"$PLUGINSDIR\\{e['file']}" /S /$CoreMode' $1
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
