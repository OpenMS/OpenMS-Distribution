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
# A superbuild over the components in manifest.json (each pinned to a ref):
#   1. the core (OpenMS) is built with its own preset and vcpkg, and installed into a
#      staging prefix (DIST_STAGE_DIR);
#   2. each add-on (OpenMS-TOPP-GUI, OpenMS-MetaProSIP, ...) is built against that
#      staging prefix exactly as against any installed OpenMS (find_package), its tests
#      run, and it is installed into the same prefix;
#   3. the tests of this project check the staged installation as a whole (one tool
#      registry, every registered tool present and starting without help);
#   4. with DIST_PACKAGE_TYPE set, every component is reconfigured with that package
#      type (as the release workflow of OpenMS does: build and test with PACKAGE_TYPE
#      none, then reconfigure and package without relinking), and the target 'package'
#      builds ONE package from the install components of all of them
#      (CPACK_INSTALL_CMAKE_PROJECTS).
#
#   cmake -S . -B build -G Ninja [-DDIST_PACKAGE_TYPE=deb]
#   cmake --build build            # 1, 2 (and 4)
#   ctest --test-dir build         # 3
#   cmake --build build --target package
#
# DIST_SOURCE_DIR_<component> (e.g. DIST_SOURCE_DIR_OpenMS_MetaProSIP) builds a local
# checkout instead of cloning the ref of the manifest.
#------------------------------------------------------------------------------
cmake_minimum_required(VERSION 3.24 FATAL_ERROR)

project("OpenMS_Distribution" NONE)

include(ExternalProject)

#------------------------------------------------------------------------------
# Options
#------------------------------------------------------------------------------
option(DIST_ENABLE_TESTING "Run the tests of each add-on before installing it, and add the tests of the staged installation." ON)
option(DIST_TEST_CORE "Also build and run the class and TOPP tests of the OpenMS core (long)." OFF)
set(DIST_PACKAGE_TYPE "none" CACHE STRING "The combined package: none, deb or tgz")
set_property(CACHE DIST_PACKAGE_TYPE PROPERTY STRINGS none deb tgz)
if(NOT DIST_PACKAGE_TYPE MATCHES "^(none|deb|tgz)$")
  message(FATAL_ERROR "DIST_PACKAGE_TYPE must be none, deb or tgz (is '${DIST_PACKAGE_TYPE}')")
endif()
set(DIST_STAGE_DIR "${PROJECT_BINARY_DIR}/stage" CACHE PATH "The staging prefix the core and the add-ons are installed into")
set(DIST_BUILD_TYPE "Release" CACHE STRING "CMAKE_BUILD_TYPE of the add-ons (the core uses its preset)")
set(DIST_ADDON_PREFIX_PATH "" CACHE STRING "Further CMAKE_PREFIX_PATH entries of the add-ons (';'-separated), e.g. Qt")
set(DIST_OPENMS_CMAKE_ARGS "" CACHE STRING "Further configure arguments of the core (';'-separated)")

## The preset of the core (CMakePresets.json of OpenMS)
if(CMAKE_HOST_SYSTEM_NAME STREQUAL "Linux" AND CMAKE_HOST_SYSTEM_PROCESSOR MATCHES "^(aarch64|arm64)$")
  set(_default_preset linux-arm64-release)
elseif(CMAKE_HOST_SYSTEM_NAME STREQUAL "Linux")
  set(_default_preset linux-x64-release)
elseif(CMAKE_HOST_SYSTEM_NAME STREQUAL "Darwin")
  set(_default_preset macos-arm64-release)
else()
  set(_default_preset windows-x64-release)
endif()
set(DIST_OPENMS_PRESET "${_default_preset}" CACHE STRING "The CMake preset of OpenMS the core is configured with")

#------------------------------------------------------------------------------
# The manifest
#------------------------------------------------------------------------------
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${PROJECT_SOURCE_DIR}/manifest.json")
file(READ "${PROJECT_SOURCE_DIR}/manifest.json" _manifest)
string(JSON DIST_VERSION GET "${_manifest}" version)
string(JSON _component_count LENGTH "${_manifest}" components)
math(EXPR _last "${_component_count} - 1")

set(DIST_COMPONENTS)        # the ExternalProject targets, core first
set(DIST_CORE "")
foreach(_i RANGE ${_last})
  string(JSON _name GET "${_manifest}" components ${_i} name)
  string(JSON _repo GET "${_manifest}" components ${_i} repository)
  string(JSON _ref  GET "${_manifest}" components ${_i} ref)
  string(JSON _kind GET "${_manifest}" components ${_i} kind)
  string(JSON _pc_count LENGTH "${_manifest}" components ${_i} packaged_components)
  set(_packaged)
  if(_pc_count GREATER 0)
    math(EXPR _pc_last "${_pc_count} - 1")
    foreach(_j RANGE ${_pc_last})
      string(JSON _pc GET "${_manifest}" components ${_i} packaged_components ${_j})
      list(APPEND _packaged "${_pc}")
    endforeach()
  endif()
  string(MAKE_C_IDENTIFIER "${_name}" _id)
  set(DIST_${_id}_NAME "${_name}")
  set(DIST_${_id}_REPOSITORY "${_repo}")
  set(DIST_${_id}_REF "${_ref}")
  set(DIST_${_id}_KIND "${_kind}")
  set(DIST_${_id}_PACKAGED_COMPONENTS ${_packaged})
  set(DIST_SOURCE_DIR_${_id} "" CACHE PATH "Local checkout of ${_name} to build instead of ${_repo} at ${_ref}")
  if(_kind STREQUAL "core")
    if(DIST_CORE)
      message(FATAL_ERROR "manifest.json: more than one component of kind 'core' (${DIST_CORE}, ${_id})")
    endif()
    set(DIST_CORE ${_id})
    list(PREPEND DIST_COMPONENTS ${_id})
  elseif(_kind STREQUAL "addon")
    list(APPEND DIST_COMPONENTS ${_id})
  else()
    message(FATAL_ERROR "manifest.json: component ${_name} has the unknown kind '${_kind}' (core or addon)")
  endif()
  if(DIST_SOURCE_DIR_${_id})
    message(STATUS "${_name}: local checkout ${DIST_SOURCE_DIR_${_id}}")
  else()
    message(STATUS "${_name}: ${_repo} at ${_ref}")
  endif()
endforeach()
if(NOT DIST_CORE)
  message(FATAL_ERROR "manifest.json: no component of kind 'core'")
endif()
message(STATUS "OpenMS distribution ${DIST_VERSION}, staged in ${DIST_STAGE_DIR}")

## Where the sources come from: a local checkout, or a clone of the ref
function(_dist_source_args out_var id)
  set(_args)
  if(DIST_SOURCE_DIR_${id})
    list(APPEND _args SOURCE_DIR "${DIST_SOURCE_DIR_${id}}" DOWNLOAD_COMMAND "" UPDATE_COMMAND "")
  else()
    list(APPEND _args GIT_REPOSITORY "${DIST_${id}_REPOSITORY}" GIT_TAG "${DIST_${id}_REF}" GIT_PROGRESS TRUE
                      UPDATE_DISCONNECTED TRUE)
    ## a shallow clone needs a branch or tag; a commit is cloned in full
    if(NOT DIST_${id}_REF MATCHES "^[0-9a-f]+$")
      list(APPEND _args GIT_SHALLOW TRUE)
    endif()
  endif()
  set(${out_var} ${_args} PARENT_SCOPE)
endfunction()

## Reconfiguring a component for packaging (DIST_PACKAGE_TYPE): the core installs its
## runtime dependencies (vcpkg libraries) and the add-ons drop the RPATH entries of the
## staging prefix only with a package type. Linux packages of the components are DEB ones;
## the generator of the combined package is chosen below.
if(NOT DIST_PACKAGE_TYPE STREQUAL "none")
  set(_component_package_type deb)
endif()

#------------------------------------------------------------------------------
# The core
#------------------------------------------------------------------------------
_dist_source_args(_core_source ${DIST_CORE})
if(NOT DIST_SOURCE_DIR_${DIST_CORE})
  ## the vcpkg registry of OpenMS (its history is needed for the version overrides)
  list(APPEND _core_source GIT_SUBMODULES vcpkg)
endif()
if(DIST_TEST_CORE)
  set(_core_testing -DENABLE_CLASS_TESTING=ON -DENABLE_TOPP_TESTING=ON)
  set(_core_test_args TEST_BEFORE_INSTALL TRUE TEST_COMMAND ${CMAKE_COMMAND} -E chdir <BINARY_DIR> ctest --output-on-failure)
else()
  set(_core_testing -DENABLE_CLASS_TESTING=OFF -DENABLE_TOPP_TESTING=OFF)
  set(_core_test_args)
endif()
string(REPLACE ";" "|" _core_extra_args "${DIST_OPENMS_CMAKE_ARGS}")

## The configuration of the core is the one OpenMS-TOPP-GUI and OpenMS-MetaProSIP build
## their CI core with (.github/actions/openms-core there): the libraries and the TOPP
## tools, none of the optional dependencies that take long to build (ONNX Runtime, the
## Thermo bridge).
ExternalProject_Add(${DIST_CORE}
  ${_core_source}
  PREFIX "${PROJECT_BINARY_DIR}/${DIST_CORE}"
  BINARY_DIR "${PROJECT_BINARY_DIR}/${DIST_CORE}/build"
  LIST_SEPARATOR |
  CONFIGURE_COMMAND ${CMAKE_COMMAND} -E chdir <SOURCE_DIR>
                    ${CMAKE_COMMAND} --preset ${DIST_OPENMS_PRESET} -B <BINARY_DIR>
                    -DCMAKE_INSTALL_PREFIX=${DIST_STAGE_DIR}
                    "-DVCPKG_MANIFEST_FEATURES=isospec|eol-bspline|simde|nlohmann-json|sqlitecpp|opentims"
                    -DBUILD_TOPP_TOOLS=ON
                    -DINSTALL_OPENMS_EXAMPLES=ON
                    ${_core_testing}
                    -DENABLE_DOCS=OFF
                    -DENABLE_TUTORIALS=OFF
                    -DOPENMS_TEST_INSTALLED_CONSUMER=OFF
                    -DOPENMS_VERIFY_INTERFACE_HEADER_SETS=OFF
                    -DWITH_ONNX=OFF
                    -DWITH_THERMO_RAW=OFF
                    -DPACKAGE_TYPE=none
                    ${_core_extra_args}
  BUILD_COMMAND ${CMAKE_COMMAND} --build <BINARY_DIR>
  ${_core_test_args}
  INSTALL_COMMAND ${CMAKE_COMMAND} --install <BINARY_DIR>
  USES_TERMINAL_CONFIGURE TRUE
  USES_TERMINAL_BUILD TRUE
)
if(_component_package_type)
  ExternalProject_Add_Step(${DIST_CORE} package_configure
    COMMAND ${CMAKE_COMMAND} -DPACKAGE_TYPE=${_component_package_type} <BINARY_DIR>
    DEPENDEES install
    COMMENT "Reconfiguring ${DIST_${DIST_CORE}_NAME} for packaging (PACKAGE_TYPE=${_component_package_type})"
  )
endif()

#------------------------------------------------------------------------------
# The add-ons: built against the staged core like against any installed OpenMS
#------------------------------------------------------------------------------
set(_addon_prefix_path "${DIST_STAGE_DIR}" ${DIST_ADDON_PREFIX_PATH})
string(REPLACE ";" "|" _addon_prefix_path "${_addon_prefix_path}")
foreach(_id IN LISTS DIST_COMPONENTS)
  if(_id STREQUAL DIST_CORE)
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
               -DENABLE_DOCS=OFF
    ${_addon_test_args}
    USES_TERMINAL_CONFIGURE TRUE
    USES_TERMINAL_BUILD TRUE
  )
  if(_component_package_type)
    ExternalProject_Add_Step(${_id} package_configure
      COMMAND ${CMAKE_COMMAND} -DPACKAGE_TYPE=${_component_package_type} <BINARY_DIR>
      DEPENDEES install
      COMMENT "Reconfiguring ${DIST_${_id}_NAME} for packaging (PACKAGE_TYPE=${_component_package_type})"
    )
  endif()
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
