# OpenMS-Distribution Agent Notes

A superbuild that builds the OpenMS core and its add-ons (manifest.json) into one staging prefix,
tests them together and builds one package. See `README.md`.

- Fetch: `python3 tools/ci/fetch_components.py --manifest manifest.json --dest _src [--install-deps]`
- Configure: `mapfile -t component_args <_src/cmake-args.txt` and
  `cmake -S . -B build -G Ninja [-DDIST_PACKAGE_TYPE=deb] "${component_args[@]}"`
- Build: `cmake --build build` (builds and tests every component; the core takes long)
- Test: `ctest --test-dir build --output-on-failure` (the staged installation as a whole)
- Package: `cmake --build build --target package`
- Bundles (Windows/macOS): `.github/workflows/bundle.yml` with `tools/bundle/bundle.py`
  (`resolve`, `nsis`, `distribution`) from the published installers of an archive folder

## Guidelines

- The components are built as they are; a change a component needs belongs in its repository
  (a PR there), not in a patch applied here.
- The add-ons must have the version of the core (`find_package(OpenMS <version> EXACT)`); bump
  `version` and all pinned commits together. Pin full commit SHAs; `ref` is the branch name the
  version string of OpenMS is made from.
- An artifact add-on (a payload of the add-on's CI) can only be combined with the core build it
  was built against (GNU build IDs, `cmake/stage_artifact.cmake`): use the published core whose
  SDK the add-on's CI used. Never relax that check.
- An add-on's tests run before it is installed into the staging prefix: afterwards its build-tree
  tool registry would register its tools a second time.
- When CI fails, investigate the root cause in the component before changing the superbuild.
- Keep PR descriptions up to date with the current state of the PR.
