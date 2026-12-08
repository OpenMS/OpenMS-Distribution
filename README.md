# OpenMS-Distribution

One installer of [OpenMS](https://github.com/OpenMS/OpenMS) together with its add-ons: the
OpenMS core plus the tools that live in their own repositories and are built against an
installed OpenMS of the same version, such as
[OpenMS-TOPP-GUI](https://github.com/OpenMS/OpenMS-TOPP-GUI) (TOPPView, TOPPAS, ...) and
[OpenMS-MetaProSIP](https://github.com/OpenMS/OpenMS-MetaProSIP).

**Status: pilot.** Linux x64: one DEB (or a tarball), built here. Windows and macOS: combined
installers ("bundles") of the published installers of the core and the add-ons (see
[Bundles](#bundles)).

## How it works

A manifest (`manifest.json` by default) pins every component. The superbuild
(`CMakeLists.txt`, CMake `ExternalProject`) then:

1. puts the **core** into a staging prefix (`<build>/stage`): built from source with its own
   preset and vcpkg, by default in the configuration of the OpenMS release packages (see
   below), or (*published*) unpacked from the DEB of an OpenMS nightly or release;
2. puts each **add-on** into the same prefix: built from source against the core exactly as
   against any installed OpenMS (`find_package(OpenMS <version> EXACT)`), its tests run before
   it is installed, and with a `doc_target` its documentation built before it is installed; or
   (*artifact*, *payload*) the runtime payload its own CI built and tested, from a CI run or
   from the archive server, after checking it (see below). Every add-on registers its tools with its own
   `share/OpenMS/TOOLS/<name>.tsv` next to the core's `OpenMS.tsv`;
3. tests the staged installation as a whole (`ctest`): every tool name is registered once, every
   registered tool is installed, and every tool starts from the installation with a clean
   environment (`cmake/check_staged_installation.cmake`);
4. with `DIST_PACKAGE_TYPE=deb` (or `tgz`), builds **one** package of all components: the
   components built from source are reconfigured with a package type (as the OpenMS release
   workflow does: build and test with `PACKAGE_TYPE=none`, then reconfigure and package without
   relinking) and contribute their install components (`CPACK_INSTALL_CMAKE_PROJECTS`); the
   published core and the payloads contribute their unpacked trees.

The DEB `openms-distribution` provides, replaces and conflicts with the packages of the single
components (`openms`, `openms-gui`, `openms-metaprosip`; the manifest's `deb_package`).

CI (`.github/workflows/build.yml`) then tests the DEB as users get it:

- **install-test**: a clean Ubuntu 24.04 container gets only the DEB and the fixtures of
  OpenMS-MetaProSIP at the commit the shipped tool was built from (both read-only), installs the
  DEB with APT, finds the executables through the package database, checks that MetaProSIP is
  registered exactly once, and reproduces both reference CSVs of its TOPP test with the installed
  tool and the installed `FuzzyDiff` (`tools/ci/test_deb_install.sh`). The same in the runtime
  image (`docker/Dockerfile`: Ubuntu 24.04 with only the DEB installed).
- **upgrade-test**: installs OpenMS 3.6.0 (package `openms`, which still contains MetaProSIP)
  first; the distribution DEB must replace it, own MetaProSIP afterwards, and pass the same test.

`build-info.json`, uploaded next to the DEB, records what went into it: the commits of the
components, the published core's version, checksums and build IDs, the payloads' checksums and
the runs that built them, the DEB's checksum and version, and the run.

## Manifest

```json
{
  "version": "3.7.0",
  "components": [ { "name": "OpenMS", "kind": "core", ... }, { "kind": "addon", ... } ]
}
```

Every component has `name`, `kind` (`core` — exactly one — or `addon`) and `deb_package` (the
package of that component alone, which the combined DEB replaces), and optionally `installer`
(its Windows and macOS installers, for the [bundles](#bundles)). Then one of:

| Mode | Fields | |
|---|---|---|
| source | `repository`, `ref`, `commit`, `packaged_components`, add-ons: optional `doc_target` | Built here from `commit` (a full SHA). `ref` is the branch the commit is checked out as: the full version string of OpenMS (e.g. `3.7.0-pre-develop-<date>`) is made from it. `packaged_components`: the install components that go into the package (`ALL`: everything `cmake --install` installs, as the OpenMS DEB does). |
| published (core) | `published: {"channel": "nightly"\|"release", "version": "<folder>"\|"latest"}` | The SDK and the installer DEB of that folder of archive.openms.de. They must come from one build (same version, same GNU build IDs of `libOpenMS`/`libOpenMS_CLI`). The add-ons built from source build against the SDK. |
| artifact (add-on) | `artifact: {"repository": "<owner/name>", "run_id": <n>, "name": "<artifact>", "sha256": "<tarball>"}` | The runtime payload an add-on's CI uploaded (e.g. `MetaProSIP-payload-Linux-X64` of OpenMS-MetaProSIP, `tools/ci/payload.py` there). |
| payload (add-on) | `payload: {"<arch>": {"url": "https://...-payload.tar.gz", "sha256": "<tarball>"}, ...}` | The runtime payload an add-on published on the archive server, per architecture (`x86_64`, `aarch64`; the build takes the one of its machine). The metadata is the `-payload.json` next to the tarball. OpenMS-MetaProSIP publishes its payloads next to the OpenMS nightlies and releases they were built against: `https://archive.openms.de/openms/OpenMSInstaller/<channel>/<folder>/OpenMS-MetaProSIP-<core>-Linux-<arch>-payload.tar.gz`; combine them with `published: {"channel": "<channel>", "version": "<folder>"}`. Unlike artifacts, they do not expire after 90 days. |

An add-on built from source can name the target that builds its documentation
(`"doc_target": "doc"`, e.g. `html-gui/` of OpenMS-TOPP-GUI, `html-metaprosip/` of
OpenMS-MetaProSIP). It is configured with `ENABLE_DOCS=ON` and the tag file of the core
documentation, with relative links to `../html` (the core documentation next to it in
`share/doc`), and the target is built before the add-on is installed. The packaged components
then include the documentation (`doc_gui`, `doc_metaprosip`). It needs doxygen
(`fetch_components.py --install-deps` installs it with the add-on's dependencies).

The add-ons must have the version of the core: they find it with `find_package(OpenMS <version>
EXACT)`. A release pins tags' commits and a released core.

### The configuration of a core built from source

`DIST_CORE_CONFIG=release` (the default) builds the core like the OpenMS release workflow builds
its packages: with the CI preset (`linux-x64-ci`, `linux-arm64-ci`: ONNX Runtime and the PeptDeep
models, the Thermo bridge, SCIEX and timsTOF support, the HTML documentation with its tag file,
the dependencies from vcpkg instead of vendored copies), without the checks only CI runs, and
with the third-party tools of the submodule THIRDPARTY of OpenMS (Comet, Sage, Percolator, MSGF+,
ThermoRawFileParser, ...), flattened for the platform (`cmake/flatten_thirdparty.cmake`) and
packaged (`SEARCH_ENGINES_DIRECTORY`). The DEB then has what the official OpenMS DEB has. The
first build of ONNX Runtime takes long; the vcpkg binary cache keeps it for later builds.
`DIST_CORE_CONFIG=minimal` builds only the libraries and TOPP tools (quick, for trying the
superbuild).

`manifests/pilot-published-artifact.json` records the pilot of the published and artifact modes: the
OpenMS nightly 2026.12.03 as published core, OpenMS-TOPP-GUI from source, and the MetaProSIP payload
its CI built against that nightly. Build it with the `manifest` input of the workflow
(`workflow_dispatch`). Its pins expire with the nightly folder and the artifact.

### Payload add-ons (artifact, payload)

An add-on payload (format 1) is a tarball of the add-on's runtime files relative to the
installation prefix, with a JSON file that lists them (paths, sizes, sha256), the tool commit,
the platform, and the core it was built against: the version and the **GNU build IDs** of the core
libraries its executables link. A build ID names one link of a library and survives stripping,
so the SDK and the installer of one OpenMS build agree, and no other build does. Before a payload
is staged (`cmake/stage_artifact.cmake`), the superbuild checks that

1. the tarball is the one the manifest pins and the one its metadata names (sha256);
2. it is for this platform;
3. it was built against exactly the staged core (build IDs);
4. it holds exactly the listed files, with their checksums, and nothing but regular files inside
   the installation prefix (checked before it is unpacked);
5. none of its files exists in the staging prefix already;
6. it registers no tool name that is registered already.

Because of 3, a payload can only be combined with the core build it was built against. The
add-on's CI and this distribution therefore take the core from the same place: the published
nightly (or release) whose SDK the add-on was built against is the manifest's published core.

Staging a payload (or a published core) again in the same build tree, after a new pin or when a
package type is added later, first removes the files the earlier run staged.

The sha256 to pin is the one the metadata names (`payload.sha256` of the `-payload.json`), after
checking it against the downloaded tarball, e.g.
`curl -fsSL <url> | sha256sum`.

Downloading the artifact of another repository needs a token with Actions read access to it; the
`GITHUB_TOKEN` of a workflow covers its own repository only. In CI, set the repository secret
`DIST_ARTIFACT_TOKEN` (a fine-grained token or GitHub App token with "Actions: read" on the
add-on repositories) before building a manifest with artifact add-ons.

## Building

```bash
python3 tools/ci/fetch_components.py --manifest manifest.json --dest _src --install-deps
```

```bash
mapfile -t component_args <_src/cmake-args.txt
cmake -S . -B build -G Ninja -DDIST_PACKAGE_TYPE=deb "${component_args[@]}"
```

```bash
cmake --build build
```

```bash
ctest --test-dir build --output-on-failure
```

```bash
cmake --build build --target package
```

`fetch_components.py` fetches the components as the manifest pins them and writes the
arguments that point the superbuild at them (`_src/cmake-args.txt`, one per line, read with
`mapfile` so that paths with spaces stay whole) and a record of what it
fetched (`_src/components.json`). `--install-deps` runs the components' `tools/ci/deps-ubuntu.sh`
(with `sudo apt-get`). Downloading payload artifacts needs the GitHub CLI (`gh`) with a token.

Options:

| Option | Default | |
|---|---|---|
| `DIST_PACKAGE_TYPE` | `none` | `deb` or `tgz` for the combined package |
| `DIST_MANIFEST` | `manifest.json` | the manifest |
| `DIST_SOURCE_DIR_<component>` | | a checkout of a source component to build, e.g. `DIST_SOURCE_DIR_OpenMS_MetaProSIP` (the name with non-identifier characters replaced by `_`); without it, the pinned commit is cloned and checked out as the branch `ref` |
| `DIST_CORE_SDK_DIR`, `DIST_CORE_DEB` | | published core: the unpacked SDK and the installer |
| `DIST_ARTIFACT_DIR_<component>` | | artifact or payload add-on: the downloaded payload and its metadata |
| `DIST_ENABLE_TESTING` | `ON` | run the tests of each add-on built from source before installing it, and the staged-installation test |
| `DIST_TEST_CORE` | `OFF` | also build and run the class and TOPP tests of a core built from source (long) |
| `DIST_CORE_CONFIG` | `release` | the configuration of a core built from source: `release` (that of the OpenMS release packages) or `minimal` |
| `DIST_OPENMS_PRESET` | per host and `DIST_CORE_CONFIG` | the CMake preset of OpenMS a core built from source is configured with (`<platform>-ci`, or `<platform>-release` for `minimal`) |
| `DIST_OPENMS_CMAKE_ARGS` | | further configure arguments of a core built from source (`;`-separated; a list value inside one argument with `\|`, e.g. `-DFOO=a\|b`) |
| `DIST_ADDON_PREFIX_PATH` | | further `CMAKE_PREFIX_PATH` entries of the add-ons (e.g. Qt) |
| `DIST_STAGE_DIR` | `<build>/stage` | the staging prefix |

## Bundles

The combined Windows and macOS installers are made from the installers the components publish
in one folder of archive.openms.de (`/OpenMSInstaller/<channel>/<folder>/`: the OpenMS
installer and the add-on installers built against it, which install into its installation;
see OpenMS-TOPP-GUI and OpenMS-MetaProSIP). They are taken as they are: their files, their
signatures and their uninstallers stay those of the components. `.github/workflows/bundle.yml`
makes them with `tools/bundle/bundle.py`:

- **Windows** (`OpenMS-Bundle-<version>-Win64.exe`, `tools/bundle/bundle.nsi.in`): an NSIS
  setup that contains the installers and runs them in order, for all users: the OpenMS
  installer with its own pages (the folder; the mode fixed with `/allusers`), then each
  selected add-on installer silently (`/S /allusers`) into that installation. It installs
  nothing itself and has no uninstaller: OpenMS and each add-on keep their entries in the list
  of installed programs, and the OpenMS uninstaller removes the add-ons first (every
  `uninstall-*.exe` of its folder). `/S` installs everything silently (`/D=<folder>`). It runs
  as administrator, because an add-on installer cannot ask for administrator rights in silent
  mode. There is no installation for the current user: elevated with an administrator's
  account, the current user would be that administrator, and an installation for all users of
  the same version would leave it unclear where the add-ons go. That stays with the separate
  installers.
- **macOS** (`OpenMS-Bundle-<version>-macOS-Silicon.pkg`): one product archive with the
  component packages of all installers. The Distribution file is the core's, with the choices
  of each add-on as a group after the core's (`bundle.py distribution`); the add-ons' checks
  for an installed core are left out. Signed and notarized with the secrets
  `APPLE_DEVELOPER_ID_INSTALLER_CERT`/`_PASSWORD`, `KEYCHAIN_PASSWORD` and
  `APPLE_APP_SPECIFIC_NOTARIZATION_PASSWORD`; notarization requires every binary in it to be
  signed with a Developer ID and the hardened runtime, i.e. signed installers of all components.

The components and installers are the manifest components with the field `installer`:
`{"prefix": "OpenMS-GUI", "title": "OpenMS GUI", "description": "..."}`, for the installers
`<prefix>-<version>-Win64.exe` and `<prefix>-<version>-macOS-Silicon.pkg`, where `<version>` is
the full version string of the core installer of the folder. The workflow takes the newest
nightly folder with a non-empty OpenMS installer by default (inputs `channel`, `folder`; the 10
newest folders are looked at).

An add-on installer with a usable record is bundled only with the OpenMS installer of that record. A
folder can hold a later build of OpenMS of the same day under the same name, so the add-ons
publish a record next to each installer, `<installer>.json` (format 1), with its sha256 and the
OpenMS installer whose SDK it was built against (file, URL, sha256; `core.installer` is `null`
for a build against an OpenMS built from source). `bundle.py resolve --download` compares that
sha256 with the downloaded OpenMS installer, and the add-on installer with its record.

- Without `require_all`, an add-on installer that is missing, empty or does not match its record
  (or whose record names no OpenMS installer) is left out with a warning; one without a usable
  record is bundled with a warning, unchecked (as the add-on installers published before the
  records were).
- With `require_all` (for a bundle that is published), each of these makes the folder unusable:
  a given folder fails the run, and with `latest` the folder before is tried (among the 10
  newest folders). So a folder whose add-on installers were published before the records cannot
  be bundled with `require_all`.

A download that fails or is cut off (also of a listing or a record) fails the run: it says
nothing about the folder, so no folder is passed over and no installer left out because of it.

Each bundle is installed on a fresh runner and the tools of every component are started
(`tools/bundle/smoke_test.sh`); on Windows the OpenMS uninstaller then has to remove OpenMS and
every add-on.

## Adding an add-on

An add-on is a CMake project that

- finds the core with `find_package(OpenMS <version> EXACT CONFIG COMPONENTS CLI)`,
- installs into the core's prefix layout (`bin/`, `share/OpenMS`, ...) and registers its TOPP
  tools in its own `share/OpenMS/TOOLS/<name>.tsv`,
- runs its tests with `ctest` against the installed core (`OPENMS_TOPP_BIN_DIR` for `FuzzyDiff`),
- puts what belongs into a package into named install components,
- optionally publishes a runtime payload from its CI (see OpenMS-MetaProSIP's
  `tools/ci/payload.py`).

Add it to the manifest (`kind: addon`, its `deb_package`, and `packaged_components` (with an
optional `doc_target`), `artifact` or `payload`). For the bundles, it publishes Windows and
macOS installers into the folder of the OpenMS installers it was built against (modelled on
those of OpenMS-TOPP-GUI: installed into the core's installation, a Windows uninstaller named
`uninstall-<name>.exe`), named in its `installer` field; `tools/bundle/smoke_test.sh` then needs
a tool of it to start (it fails for a component it knows no tool of).

## License

BSD 3-Clause, as OpenMS (see [LICENSE](LICENSE)).
