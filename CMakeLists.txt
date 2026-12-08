# Copyright (c) 2002-present, OpenMS Inc. -- EKU Tuebingen, ETH Zurich, and FU Berlin
# SPDX-License-Identifier: BSD-3-Clause
#
# --------------------------------------------------------------------------
# $Maintainer: Timo Sachsenberg $
# $Authors: Timo Sachsenberg $
# --------------------------------------------------------------------------

#------------------------------------------------------------------------------
# OpenMS-Distribution: one installer of OpenMS together with its add-ons.
#
# A superbuild over the components of a manifest (manifest.json; see README.md):
#   1. the core (OpenMS) goes into a staging prefix (DIST_STAGE_DIR): built from source
#      with its own preset and vcpkg, or (published) unpacked from the DEB of an OpenMS
#      nightly or release, whose SDK the add-ons then build against;
#   2. each add-on (OpenMS-TOPP-GUI, OpenMS-MetaProSIP, ...) goes into the same prefix:
#      built from source against the core exactly as against any installed OpenMS
#      (find_package), its tests run before it is installed; or (artifact, payload) the
#      runtime payload its own CI built and tested, from a CI run or the archive server,
#      after checking that it was built against exactly this core (GNU build IDs), that it
#      is what its metadata lists, and that it overwrites nothing and registers no tool a
#      second time (cmake/stage_artifact.cmake);
#   3. the tests of this project check the staged installation as a whole (one tool
#      registry, every registered tool present and starting without help);
#   4. with DIST_PACKAGE_TYPE set, the components built from source are reconfigured with
#      that package type (as the release workflow of OpenMS does: build and test with
#      PACKAGE_TYPE none, then reconfigure and package without relinking), and the target
#      'package' builds ONE package from all components: the install components of those
#      built here (CPACK_INSTALL_CMAKE_PROJECTS), the unpacked published core and the
#      payloads (CPACK_INSTALLED_DIRECTORIES).
#
#   python3 tools/ci/fetch_components.py --manifest manifest.json --dest _src
#   mapfile -t component_args <_src/cmake-args.txt
#   cmake -S . -B build -G Ninja [-DDIST_PACKAGE_TYPE=deb] "${component_args[@]}"
#   cmake --build build            # 1, 2 (and 4)
#   ctest --test-dir build         # 3
#   cmake --build build --target package
#
# tools/ci/fetch_components.py fetches the components as the manifest pins them and writes
# the arguments that point the superbuild at them (DIST_SOURCE_DIR_<component>,
# DIST_CORE_SDK_DIR and DIST_CORE_DEB, DIST_ARTIFACT_DIR_<component>). Without
# DIST_SOURCE_DIR_<component>, a source component is cloned at its pinned commit, checked
# out as the branch 'ref' like fetch_components.py does.
#------------------------------------------------------------------------------
cmake_minimum_required(VERSION 3.24 FATAL_ERROR)

project("OpenMS_Distribution" NONE)

include(ExternalProject)

#------------------------------------------------------------------------------
# Options
#------------------------------------------------------------------------------
option(DIST_ENABLE_TESTING "Run the tests of each add-on built from source before installing it, and add the tests of the staged installation." ON)
option(DIST_TEST_CORE "Also build and run the class and TOPP tests of the OpenMS core when it is built from source (long)." OFF)
set(DIST_PACKAGE_TYPE "none" CACHE STRING "The combined package: none, deb or tgz")
set_property(CACHE DIST_PACKAGE_TYPE PROPERTY STRINGS none deb tgz)
if(NOT DIST_PACKAGE_TYPE MATCHES "^(none|deb|tgz)$")
  message(FATAL_ERROR "DIST_PACKAGE_TYPE must be none, deb or tgz (is '${DIST_PACKAGE_TYPE}')")
endif()
set(DIST_MANIFEST "${PROJECT_SOURCE_DIR}/manifest.json" CACHE FILEPATH "The manifest of the distribution")
set(DIST_STAGE_DIR "${PROJECT_BINARY_DIR}/stage" CACHE PATH "The staging prefix the core and the add-ons are installed into")
set(DIST_BUILD_TYPE "Release" CACHE STRING "CMAKE_BUILD_TYPE of the add-ons (the core uses its preset)")
set(DIST_ADDON_PREFIX_PATH "" CACHE STRING "Further CMAKE_PREFIX_PATH entries of the add-ons (';'-separated), e.g. Qt")
set(DIST_OPENMS_CMAKE_ARGS "" CACHE STRING "Further configure arguments of the core built from source (';'-separated; a list value inside one argument with '|', e.g. -DFOO=a|b)")
set(DIST_CORE_CONFIG "release" CACHE STRING "The configuration of a core built from source: release (that of the OpenMS release packages) or minimal (libraries and TOPP tools only, quick)")
set_property(CACHE DIST_CORE_CONFIG PROPERTY STRINGS release minimal)
if(NOT DIST_CORE_CONFIG MATCHES "^(release|minimal)$")
  message(FATAL_ERROR "DIST_CORE_CONFIG must be release or minimal (is '${DIST_CORE_CONFIG}')")
endif()
set(DIST_CORE_SDK_DIR "" CACHE PATH "Published core: the unpacked OpenMS SDK (tools/ci/fetch_components.py)")
set(DIST_CORE_DEB "" CACHE FILEPATH "Published core: the OpenMS installer DEB of the same build as the SDK")

## The preset of the core (CMakePresets.json of OpenMS): for the release configuration the
## CI preset, which the OpenMS release workflow builds its packages with
## (.github/actions/build there); for the minimal one the plain release preset.
if(CMAKE_HOST_SYSTEM_NAME STREQUAL "Linux" AND CMAKE_HOST_SYSTEM_PROCESSOR MATCHES "^(aarch64|arm64)$")
  set(_preset_platform linux-arm64)
elseif(CMAKE_HOST_SYSTEM_NAME STREQUAL "Linux")
  set(_preset_platform linux-x64)
elseif(CMAKE_HOST_SYSTEM_NAME STREQUAL "Darwin")
  set(_preset_platform macos-arm64)
else()
  set(_preset_platform windows-x64)
endif()
if(DIST_CORE_CONFIG STREQUAL "release")
  set(_default_preset ${_preset_platform}-ci)
else()
  set(_default_preset ${_preset_platform}-release)
endif()
set(DIST_OPENMS_PRESET "" CACHE STRING "The CMake preset of OpenMS the core is configured with (empty: ${_preset_platform}-ci for DIST_CORE_CONFIG=release, ${_preset_platform}-release for minimal)")
if(DIST_OPENMS_PRESET)
  set(_core_preset "${DIST_OPENMS_PRESET}")
else()
  set(_core_preset "${_default_preset}")
endif()

#------------------------------------------------------------------------------
# The manifest
#------------------------------------------------------------------------------
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${DIST_MANIFEST}")
file(READ "${DIST_MANIFEST}" _manifest)
string(JSON DIST_VERSION GET "${_manifest}" version)
string(JSON _component_count LENGTH "${_manifest}" components)
math(EXPR _last "${_component_count} - 1")

## the value of an optional member, or <default>
function(_dist_json_or out_var default)
  string(JSON _value ERROR_VARIABLE _error GET "${_manifest}" ${ARGN})
  if(_error)
    set(_value "${default}")
  endif()
  set(${out_var} "${_value}" PARENT_SCOPE)
endfunction()

set(DIST_COMPONENTS)        # the components, core first
set(DIST_CORE "")
foreach(_i RANGE ${_last})
  string(JSON _name GET "${_manifest}" components ${_i} name)
  string(JSON _kind GET "${_manifest}" components ${_i} kind)
  _dist_json_or(_repo "" components ${_i} repository)
  _dist_json_or(_ref "" components ${_i} ref)
  _dist_json_or(_commit "" components ${_i} commit)
  _dist_json_or(_deb_package "" components ${_i} deb_package)
  _dist_json_or(_published "" components ${_i} published)
  _dist_json_or(_artifact "" components ${_i} artifact)
  _dist_json_or(_payload "" components ${_i} payload)
  _dist_json_or(_doc_target "" components ${_i} doc_target)
  string(MAKE_C_IDENTIFIER "${_name}" _id)
  set(DIST_${_id}_NAME "${_name}")
  set(DIST_${_id}_KIND "${_kind}")
  set(DIST_${_id}_REPOSITORY "${_repo}")
  set(DIST_${_id}_REF "${_ref}")
  set(DIST_${_id}_COMMIT "${_commit}")
  set(DIST_${_id}_DOC_TARGET "${_doc_target}")
  if(_deb_package STREQUAL "")
    string(TOLOWER "${_name}" _deb_package)
  endif()
  set(DIST_${_id}_DEB_PACKAGE "${_deb_package}")

  set(_packaged)
  string(JSON _pc_count ERROR_VARIABLE _error LENGTH "${_manifest}" components ${_i} packaged_components)
  if(NOT _error AND _pc_count GREATER 0)
    math(EXPR _pc_last "${_pc_count} - 1")
    foreach(_j RANGE ${_pc_last})
      string(JSON _pc GET "${_manifest}" components ${_i} packaged_components ${_j})
      list(APPEND _packaged "${_pc}")
    endforeach()
  endif()
  set(DIST_${_id}_PACKAGED_COMPONENTS ${_packaged})

  if(_kind STREQUAL "core")
    if(DIST_CORE)
      message(FATAL_ERROR "${DIST_MANIFEST}: more than one component of kind 'core' (${DIST_CORE}, ${_id})")
    endif()
    if(_artifact OR _payload)
      message(FATAL_ERROR "${DIST_MANIFEST}: the core cannot be an artifact or payload (use 'published')")
    endif()
    set(DIST_CORE ${_id})
    list(PREPEND DIST_COMPONENTS ${_id})
    set(DIST_${_id}_MODE source)
    if(_published)
      set(DIST_${_id}_MODE published)
    endif()
  elseif(_kind STREQUAL "addon")
    if(_published)
      message(FATAL_ERROR "${DIST_MANIFEST}: ${_name}: only the core can be 'published'")
    endif()
    list(APPEND DIST_COMPONENTS ${_id})
    set(DIST_${_id}_MODE source)
    if(_artifact AND _payload)
      message(FATAL_ERROR "${DIST_MANIFEST}: ${_name}: 'artifact' and 'payload' exclude each other")
    endif()
    if(_artifact)
      set(DIST_${_id}_MODE artifact)
      string(JSON DIST_${_id}_ARTIFACT_SHA256 GET "${_artifact}" sha256)
      set(DIST_ARTIFACT_DIR_${_id} "" CACHE PATH "${_name}: the downloaded payload artifact (tools/ci/fetch_components.py)")
    elseif(_payload)
      ## a payload of the archive server is staged like an artifact: the pin of this
      ## machine's architecture (the architecture names of the payloads, uname -m)
      set(DIST_${_id}_MODE artifact)
      string(JSON DIST_${_id}_ARTIFACT_SHA256 ERROR_VARIABLE _error GET "${_payload}" ${CMAKE_HOST_SYSTEM_PROCESSOR} sha256)
      if(_error)
        message(FATAL_ERROR "${DIST_MANIFEST}: ${_name}: no payload pinned for ${CMAKE_HOST_SYSTEM_PROCESSOR}")
      endif()
      set(DIST_ARTIFACT_DIR_${_id} "" CACHE PATH "${_name}: the downloaded payload (tools/ci/fetch_components.py)")
    endif()
  else()
    message(FATAL_ERROR "${DIST_MANIFEST}: component ${_name} has the unknown kind '${_kind}' (core or addon)")
  endif()

  if(DIST_${_id}_MODE STREQUAL "source")
    if(_repo STREQUAL "" OR _commit STREQUAL "")
      message(FATAL_ERROR "${DIST_MANIFEST}: ${_name} is built from source and needs 'repository' and 'commit'")
    endif()
    if(NOT DIST_${_id}_PACKAGED_COMPONENTS)
      message(FATAL_ERROR "${DIST_MANIFEST}: ${_name} is built from source and needs a non-empty "
                          "'packaged_components' (the install components that go into the package; ALL for "
                          "everything it installs)")
    endif()
    set(DIST_SOURCE_DIR_${_id} "" CACHE PATH "Local checkout of ${_name} to build instead of ${_repo} at ${_commit}")
    if(DIST_SOURCE_DIR_${_id})
      message(STATUS "${_name}: source, local checkout ${DIST_SOURCE_DIR_${_id}}")
    else()
      message(STATUS "${_name}: source, ${_repo} at ${_commit} (${_ref})")
    endif()
  elseif(DIST_${_id}_MODE STREQUAL "published")
    if(NOT IS_DIRECTORY "${DIST_CORE_SDK_DIR}" OR NOT EXISTS "${DIST_CORE_DEB}")
      message(FATAL_ERROR "${_name} is a published core: set DIST_CORE_SDK_DIR and DIST_CORE_DEB "
                          "(tools/ci/fetch_components.py fetches both and writes the arguments)")
    endif()
    file(STRINGS "${DIST_CORE_SDK_DIR}/lib/cmake/OpenMS/OpenMSConfig.cmake" _fs REGEX "^set\\(OpenMS_VERSION_FULLSTRING ")
    string(REGEX REPLACE "^set\\(OpenMS_VERSION_FULLSTRING \"([^\"]*)\"\\).*" "\\1" DIST_CORE_FULLSTRING "${_fs}")
    message(STATUS "${_name}: published, OpenMS ${DIST_CORE_FULLSTRING} (SDK ${DIST_CORE_SDK_DIR}, installer ${DIST_CORE_DEB})")
  else()
    if(NOT IS_DIRECTORY "${DIST_ARTIFACT_DIR_${_id}}")
      message(FATAL_ERROR "${_name} is an artifact: set DIST_ARTIFACT_DIR_${_id} "
                          "(tools/ci/fetch_components.py downloads it and writes the argument)")
    endif()
    message(STATUS "${_name}: artifact ${DIST_ARTIFACT_DIR_${_id}}")
  endif()
endforeach()
if(NOT DIST_CORE)
  message(FATAL_ERROR "${DIST_MANIFEST}: no component of kind 'core'")
endif()
message(STATUS "OpenMS distribution ${DIST_VERSION}, staged in ${DIST_STAGE_DIR}")

## Where the sources of a component built from source come from: a local checkout, or a
## clone of the pinned commit
function(_dist_source_args out_var id)
  if(DIST_SOURCE_DIR_${id})
    set(_args SOURCE_DIR "${DIST_SOURCE_DIR_${id}}" DOWNLOAD_COMMAND "" UPDATE_COMMAND "")
  else()
    set(_args GIT_REPOSITORY "${DIST_${id}_REPOSITORY}" GIT_TAG "${DIST_${id}_COMMIT}" GIT_PROGRESS TRUE
              UPDATE_DISCONNECTED TRUE)
  endif()
  set(${out_var} ${_args} PARENT_SCOPE)
endfunction()

## A clone of the pinned commit is checked out as the local branch 'ref', as
## tools/ci/fetch_components.py does: the full version string of OpenMS is made from the
## branch name (a detached HEAD would give '<version>-pre-HEAD-<date>'). Right after the
## clone: the disconnected update step that follows leaves HEAD alone when it is at the
## pinned commit already (and the always-run 'update' step stays out of the build).
function(_dist_checkout_ref id)
  if(DIST_SOURCE_DIR_${id} OR DIST_${id}_REF STREQUAL "")
    return()
  endif()
  find_package(Git REQUIRED)
  ExternalProject_Add_Step(${id} checkout_ref
    COMMAND "${GIT_EXECUTABLE}" checkout -q -B "${DIST_${id}_REF}" "${DIST_${id}_COMMIT}"
    WORKING_DIRECTORY <SOURCE_DIR>
    DEPENDEES download
    DEPENDERS configure
    COMMENT "Checking out ${DIST_${id}_NAME} ${DIST_${id}_COMMIT} as the branch ${DIST_${id}_REF}"
  )
endfunction()

## A component built from source is configured, built, tested and staged again when its pin
## changes, also from a local checkout (DIST_SOURCE_DIR_<component>): fetch_components.py
## checks the new commit out in the same directory, which changes no command of the
## ExternalProject. The pin is written to <build>/<component>/pin.txt, which changes only
## with the pin (file(CONFIGURE) leaves an unchanged file alone), and the configure step
## depends on it; DIST_<component>_PIN_FILE names it for further steps (THIRDPARTY).
function(_dist_source_pin id)
  set(_pin "${PROJECT_BINARY_DIR}/${id}/pin.txt")
  set(_content "${DIST_${id}_REPOSITORY} ${DIST_${id}_COMMIT} ${DIST_${id}_REF}")
  file(CONFIGURE OUTPUT "${_pin}" CONTENT "@_content@\n" @ONLY)
  ExternalProject_Add_StepDependencies(${id} configure "${_pin}")
  set(DIST_${id}_PIN_FILE "${_pin}" PARENT_SCOPE)
endfunction()

## Reconfiguring a component built from source for packaging (DIST_PACKAGE_TYPE): the core
## installs its runtime dependencies (vcpkg libraries) and the add-ons drop the RPATH
## entries of the staging prefix only with a package type. Linux packages of the
## components are DEB ones; the generator of the combined package is chosen below.
if(NOT DIST_PACKAGE_TYPE STREQUAL "none")
  set(_component_package_type deb)
endif()
function(_dist_package_configure id)
  if(_component_package_type)
    ExternalProject_Add_Step(${id} package_configure
      COMMAND ${CMAKE_COMMAND} -DPACKAGE_TYPE=${_component_package_type} ${ARGN} <BINARY_DIR>
      DEPENDEES install
      COMMENT "Reconfiguring ${DIST_${id}_NAME} for packaging (PACKAGE_TYPE=${_component_package_type})"
    )
  endif()
endfunction()

#------------------------------------------------------------------------------
# The core
#------------------------------------------------------------------------------
if(DIST_${DIST_CORE}_MODE STREQUAL "source")
  _dist_source_args(_core_source ${DIST_CORE})
  if(NOT DIST_SOURCE_DIR_${DIST_CORE})
    ## the vcpkg registry of OpenMS (its history is needed for the version overrides);
    ## THIRDPARTY for the release configuration (see the step 'thirdparty' below)
    if(DIST_CORE_CONFIG STREQUAL "release")
      list(APPEND _core_source GIT_SUBMODULES vcpkg THIRDPARTY)
    else()
      list(APPEND _core_source GIT_SUBMODULES vcpkg)
    endif()
  endif()
  if(DIST_TEST_CORE)
    set(_core_testing -DENABLE_CLASS_TESTING=ON -DENABLE_TOPP_TESTING=ON)
    set(_core_test_args TEST_BEFORE_INSTALL TRUE TEST_COMMAND ${CMAKE_COMMAND} -E chdir <BINARY_DIR> ctest --output-on-failure)
  else()
    set(_core_testing -DENABLE_CLASS_TESTING=OFF -DENABLE_TOPP_TESTING=OFF)
    set(_core_test_args)
  endif()
  if(DIST_CORE_CONFIG STREQUAL "release")
    ## The configuration of the OpenMS release packages: the CI preset as the release
    ## workflow of OpenMS uses it (ONNX Runtime, the Thermo bridge, SCIEX, timsTOF, the
    ## documentation, the dependencies from vcpkg instead of the vendored copies), without
    ## the checks only CI runs (installed-consumer test, header-set verification).
    set(_core_config_args
      -DOPENMS_TEST_INSTALLED_CONSUMER=OFF
      -DOPENMS_VERIFY_INTERFACE_HEADER_SETS=OFF)
  else()
    ## The configuration OpenMS-TOPP-GUI and OpenMS-MetaProSIP build their source CI core
    ## with (.github/actions/openms-core there): the libraries and the TOPP tools, none of
    ## the optional dependencies that take long to build (ONNX Runtime, the Thermo bridge).
    set(_core_config_args
      "-DVCPKG_MANIFEST_FEATURES=isospec|eol-bspline|simde|nlohmann-json|sqlitecpp|opentims"
      -DBUILD_TOPP_TOOLS=ON
      -DINSTALL_OPENMS_EXAMPLES=ON
      -DENABLE_DOCS=OFF
      -DENABLE_TUTORIALS=OFF
      -DOPENMS_TEST_INSTALLED_CONSUMER=OFF
      -DOPENMS_VERIFY_INTERFACE_HEADER_SETS=OFF
      -DWITH_ONNX=OFF
      -DWITH_THERMO_RAW=OFF)
  endif()
  message(STATUS "${DIST_${DIST_CORE}_NAME}: configuration ${DIST_CORE_CONFIG} (preset ${_core_preset})")
  ExternalProject_Add(${DIST_CORE}
    ${_core_source}
    PREFIX "${PROJECT_BINARY_DIR}/${DIST_CORE}"
    BINARY_DIR "${PROJECT_BINARY_DIR}/${DIST_CORE}/build"
    LIST_SEPARATOR |
    CONFIGURE_COMMAND ${CMAKE_COMMAND} -E chdir <SOURCE_DIR>
                      ${CMAKE_COMMAND} --preset ${_core_preset} -B <BINARY_DIR>
                      -DCMAKE_INSTALL_PREFIX=${DIST_STAGE_DIR}
                      ${_core_config_args}
                      ${_core_testing}
                      -DPACKAGE_TYPE=none
                      ${DIST_OPENMS_CMAKE_ARGS}
    BUILD_COMMAND ${CMAKE_COMMAND} --build <BINARY_DIR>
    ${_core_test_args}
    INSTALL_COMMAND ${CMAKE_COMMAND} --install <BINARY_DIR>
    USES_TERMINAL_CONFIGURE TRUE
    USES_TERMINAL_BUILD TRUE
  )
  _dist_checkout_ref(${DIST_CORE})
  _dist_source_pin(${DIST_CORE})
  if(DIST_CORE_CONFIG STREQUAL "release")
    ## The search engines and other third-party tools of the release packages: the
    ## submodule THIRDPARTY of OpenMS, flattened for this platform as the OpenMS CI does
    ## (cmake/flatten_thirdparty.cmake). OpenMS installs them only with a package type,
    ## so they go into the package (reconfigured with SEARCH_ENGINES_DIRECTORY), not into
    ## the staging prefix.
    set(_core_thirdparty_dir "${PROJECT_BINARY_DIR}/${DIST_CORE}/thirdparty")
    ExternalProject_Add_Step(${DIST_CORE} thirdparty
      COMMAND ${CMAKE_COMMAND} -DSOURCE=<SOURCE_DIR>/THIRDPARTY
                               -DSYSTEM=${CMAKE_HOST_SYSTEM_NAME}
                               -DPROCESSOR=${CMAKE_HOST_SYSTEM_PROCESSOR}
                               -DDEST=${_core_thirdparty_dir}
                               -P "${PROJECT_SOURCE_DIR}/cmake/flatten_thirdparty.cmake"
      DEPENDEES download
      DEPENDERS configure
      DEPENDS "${PROJECT_SOURCE_DIR}/cmake/flatten_thirdparty.cmake" "${DIST_${DIST_CORE}_PIN_FILE}"
      COMMENT "Flattening THIRDPARTY of ${DIST_${DIST_CORE}_NAME} for ${CMAKE_HOST_SYSTEM_NAME} ${CMAKE_HOST_SYSTEM_PROCESSOR}"
    )
    _dist_package_configure(${DIST_CORE} -DSEARCH_ENGINES_DIRECTORY=${_core_thirdparty_dir})
  else()
    _dist_package_configure(${DIST_CORE})
  endif()
  ## the add-ons build against the staged core
  set(_addon_core_prefix "${DIST_STAGE_DIR}")
else()
  ## The published core: the installer DEB unpacked into the staging prefix (and into
  ## <build>/<core>/payload for the package); the add-ons build against its SDK, which
  ## tools/ci/fetch_components.py checked to be of the same build (GNU build IDs).
  set(DIST_${DIST_CORE}_PAYLOAD_DIR "${PROJECT_BINARY_DIR}/${DIST_CORE}/payload")
  ExternalProject_Add(${DIST_CORE}
    PREFIX "${PROJECT_BINARY_DIR}/${DIST_CORE}"
    DOWNLOAD_COMMAND ""
    CONFIGURE_COMMAND ""
    BUILD_COMMAND ""
    INSTALL_COMMAND ${CMAKE_COMMAND} -DDEB=${DIST_CORE_DEB}
                                     -DPAYLOAD_DIR=${DIST_${DIST_CORE}_PAYLOAD_DIR}
                                     -DSTAGE_DIR=${DIST_STAGE_DIR}
                                     -P "${PROJECT_SOURCE_DIR}/cmake/stage_core_deb.cmake"
  )
  ## staged again when the installer changes (also with generators that do not track the
  ## command line) or the staging scripts do
  ExternalProject_Add_StepDependencies(${DIST_CORE} install "${DIST_CORE_DEB}"
    "${PROJECT_SOURCE_DIR}/cmake/stage_core_deb.cmake" "${PROJECT_SOURCE_DIR}/cmake/unstage_payload.cmake")
  set(_addon_core_prefix "${DIST_CORE_SDK_DIR}")
endif()

#------------------------------------------------------------------------------
# The add-ons built from source: against the core like against any installed OpenMS
#------------------------------------------------------------------------------
## The documentation of an add-on (its manifest entry names the target that builds it,
## doc_target): linked into the documentation of the core through the core's tag file, with
## the location ../html, which is where the core documentation is relative to the add-on's
## (html-gui/, html-metaprosip/ next to html/ in share/doc, as on the archive server). The
## published core has it (from its installer), the source core in the release configuration.
find_program(DIST_DOXYGEN_EXECUTABLE doxygen)
set(_core_tagfile "${DIST_STAGE_DIR}/share/doc/OpenMS.tag")
if(DIST_${DIST_CORE}_MODE STREQUAL "published" OR DIST_CORE_CONFIG STREQUAL "release")
  set(_addon_doc_args "-DOPENMS_DOXYGEN_TAGFILE=${_core_tagfile}=../html")
else()
  set(_addon_doc_args "-DOPENMS_DOXYGEN_TAGFILE=")
endif()

set(_addon_prefix_path "${_addon_core_prefix}" ${DIST_ADDON_PREFIX_PATH})
string(REPLACE ";" "|" _addon_prefix_path "${_addon_prefix_path}")
set(_source_addons)
foreach(_id IN LISTS DIST_COMPONENTS)
  if(NOT DIST_${_id}_KIND STREQUAL "addon" OR NOT DIST_${_id}_MODE STREQUAL "source")
    continue()
  endif()
  _dist_source_args(_addon_source ${_id})
  if(DIST_ENABLE_TESTING)
    ## before the installation: once this add-on's tool registry is in the staging prefix,
    ## its build-tree registry would register its tools a second time in the tests
    set(_addon_test_args TEST_BEFORE_INSTALL TRUE TEST_COMMAND ${CMAKE_COMMAND} -E chdir <BINARY_DIR> ctest --output-on-failure)
  else()
    set(_addon_test_args)
  endif()
  set(_doc_target "${DIST_${_id}_DOC_TARGET}")
  if(_doc_target AND NOT DIST_DOXYGEN_EXECUTABLE)
    message(WARNING "${DIST_${_id}_NAME}: no doxygen; its documentation (target ${_doc_target}) is not built "
                    "and not packaged")
    set(_doc_target "")
  endif()
  if(_doc_target)
    set(_addon_docs -DENABLE_DOCS=ON ${_addon_doc_args})
  else()
    set(_addon_docs -DENABLE_DOCS=OFF)
  endif()
  ExternalProject_Add(${_id}
    ${_addon_source}
    PREFIX "${PROJECT_BINARY_DIR}/${_id}"
    BINARY_DIR "${PROJECT_BINARY_DIR}/${_id}/build"
    DEPENDS ${DIST_CORE}
    LIST_SEPARATOR |
    CMAKE_ARGS -DCMAKE_BUILD_TYPE=${DIST_BUILD_TYPE}
               -DCMAKE_PREFIX_PATH=${_addon_prefix_path}
               -DCMAKE_INSTALL_PREFIX=${DIST_STAGE_DIR}
               -DOPENMS_TOPP_BIN_DIR=${DIST_STAGE_DIR}/bin
               -DPACKAGE_TYPE=none
               ${_addon_docs}
    ${_addon_test_args}
    USES_TERMINAL_CONFIGURE TRUE
    USES_TERMINAL_BUILD TRUE
  )
  _dist_checkout_ref(${_id})
  _dist_source_pin(${_id})
  if(_doc_target)
    ## before the installation: the documentation generators run the add-on's tools with
    ## its build-tree tool registry, which would register them a second time once its
    ## registry is in the staging prefix
    ExternalProject_Add_Step(${_id} doc
      COMMAND ${CMAKE_COMMAND} --build <BINARY_DIR> --target ${_doc_target}
      DEPENDEES build
      DEPENDERS install
      USES_TERMINAL TRUE
      COMMENT "Building the documentation of ${DIST_${_id}_NAME}"
    )
  endif()
  _dist_package_configure(${_id})
  list(APPEND _source_addons ${_id})
endforeach()

#------------------------------------------------------------------------------
# The add-ons taken as payloads of their own CI: staged after the core and the add-ons
# built here, so that the checks for overwritten files and registered tool names see all
# of them (cmake/stage_artifact.cmake)
#------------------------------------------------------------------------------
set(_staged_before ${DIST_CORE} ${_source_addons})
foreach(_id IN LISTS DIST_COMPONENTS)
  if(NOT DIST_${_id}_MODE STREQUAL "artifact")
    continue()
  endif()
  set(DIST_${_id}_PAYLOAD_DIR "${PROJECT_BINARY_DIR}/${_id}/payload")
  ExternalProject_Add(${_id}
    PREFIX "${PROJECT_BINARY_DIR}/${_id}"
    DEPENDS ${_staged_before}
    DOWNLOAD_COMMAND ""
    CONFIGURE_COMMAND ""
    BUILD_COMMAND ""
    INSTALL_COMMAND ${CMAKE_COMMAND} -DNAME=${DIST_${_id}_NAME}
                                     -DARTIFACT_DIR=${DIST_ARTIFACT_DIR_${_id}}
                                     -DEXPECTED_SHA256=${DIST_${_id}_ARTIFACT_SHA256}
                                     -DPAYLOAD_DIR=${DIST_${_id}_PAYLOAD_DIR}
                                     -DSTAGE_DIR=${DIST_STAGE_DIR}
                                     -DHOST_PROCESSOR=${CMAKE_HOST_SYSTEM_PROCESSOR}
                                     -P "${PROJECT_SOURCE_DIR}/cmake/stage_artifact.cmake"
  )
  ## staged again when the downloaded payload changes or the staging scripts do
  file(GLOB _artifact_files "${DIST_ARTIFACT_DIR_${_id}}/*-payload.tar.gz" "${DIST_ARTIFACT_DIR_${_id}}/*-payload.json")
  ExternalProject_Add_StepDependencies(${_id} install ${_artifact_files}
    "${PROJECT_SOURCE_DIR}/cmake/stage_artifact.cmake" "${PROJECT_SOURCE_DIR}/cmake/unstage_payload.cmake")
  list(APPEND _staged_before ${_id})
endforeach()

#------------------------------------------------------------------------------
# Tests of the staged installation as a whole
#------------------------------------------------------------------------------
if(DIST_ENABLE_TESTING)
  enable_testing()
  add_test(NAME staged_installation
           COMMAND ${CMAKE_COMMAND}
                   -DSTAGE_DIR=${DIST_STAGE_DIR}
                   -DSCRATCH_DIR=${PROJECT_BINARY_DIR}/staged_installation_test
                   -P "${PROJECT_SOURCE_DIR}/cmake/check_staged_installation.cmake")
endif()

#------------------------------------------------------------------------------
# The combined package
#------------------------------------------------------------------------------
if(NOT DIST_PACKAGE_TYPE STREQUAL "none")
  include(cmake/package.cmake)
endif()
