# OpenMS-Distribution Agent Notes

A superbuild that builds the OpenMS core and its add-ons (manifest.json) into one staging prefix,
tests them together and builds one package. See `README.md`.

- Configure: `cmake -S . -B build -G Ninja [-DDIST_PACKAGE_TYPE=deb] [-DDIST_SOURCE_DIR_<component>=<checkout>]`
- Build: `cmake --build build` (builds and tests every component; the core takes long)
- Test: `ctest --test-dir build --output-on-failure` (the staged installation as a whole)
- Package: `cmake --build build --target package`

## Guidelines

- The components are built as they are; a change a component needs belongs in its repository
  (a PR there), not in a patch applied here.
- The add-ons must have the version of the core (`find_package(OpenMS <version> EXACT)`); bump
  `version` and all refs together.
- An add-on's tests run before it is installed into the staging prefix: afterwards its build-tree
  tool registry would register its tools a second time.
- When CI fails, investigate the root cause in the component before changing the superbuild.
- Keep PR descriptions up to date with the current state of the PR.
