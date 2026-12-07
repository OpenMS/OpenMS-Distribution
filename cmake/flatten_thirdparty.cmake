# Copyright (c) 2002-present, OpenMS Inc. -- EKU Tuebingen, ETH Zurich, and FU Berlin
# SPDX-License-Identifier: BSD-3-Clause
#
# --------------------------------------------------------------------------
# $Maintainer: Timo Sachsenberg $
# $Authors: Timo Sachsenberg $
# --------------------------------------------------------------------------

### The third-party tools of the OpenMS release packages (search engines, ThermoRawFileParser,
### ...) for one platform: the submodule THIRDPARTY of OpenMS (github.com/OpenMS/THIRDPARTY)
### flattened like the CI of OpenMS does it (.github/actions/dependencies there):
###   <SOURCE>/<Linux|MacOS|Windows>/<processor>/*  and  <SOURCE>/All/*  ->  <DEST>/
### OpenMS installs <DEST> into its packages when configured with
### -DSEARCH_ENGINES_DIRECTORY=<DEST> and a package type.
###
### Arguments:
###   SOURCE     the THIRDPARTY checkout
###   SYSTEM     CMAKE_HOST_SYSTEM_NAME (Linux, Darwin, Windows)
###   PROCESSOR  CMAKE_HOST_SYSTEM_PROCESSOR (uname -m: x86_64, aarch64, arm64, AMD64)
###   DEST       the flattened folder (replaced)

foreach(_required SOURCE SYSTEM PROCESSOR DEST)
  if(NOT DEFINED ${_required})
    message(FATAL_ERROR "flatten_thirdparty.cmake: -D${_required}= is required")
  endif()
endforeach()

if(SYSTEM STREQUAL "Darwin")
  set(_platform MacOS)
else()
  set(_platform "${SYSTEM}")
endif()
## the folder names of THIRDPARTY are those of uname -m (the CI copies $(uname -m))
if(PROCESSOR STREQUAL "AMD64")
  set(PROCESSOR x86_64)
endif()

set(_arch_dir "${SOURCE}/${_platform}/${PROCESSOR}")
set(_all_dir "${SOURCE}/All")
if(NOT IS_DIRECTORY "${_arch_dir}" OR NOT IS_DIRECTORY "${_all_dir}")
  message(FATAL_ERROR "${SOURCE} has no ${_platform}/${PROCESSOR} and All: the submodule THIRDPARTY of OpenMS is not "
                      "checked out (git submodule update --init THIRDPARTY), or has no tools for this platform. "
                      "The release configuration (DIST_CORE_CONFIG=release) packages them.")
endif()

file(REMOVE_RECURSE "${DEST}")
file(MAKE_DIRECTORY "${DEST}")
foreach(_dir "${_arch_dir}" "${_all_dir}")
  file(GLOB _entries LIST_DIRECTORIES true "${_dir}/*")
  foreach(_entry IN LISTS _entries)
    file(COPY "${_entry}" DESTINATION "${DEST}" USE_SOURCE_PERMISSIONS)
  endforeach()
endforeach()
file(GLOB _tools RELATIVE "${DEST}" LIST_DIRECTORIES true "${DEST}/*")
list(JOIN _tools ", " _tools)
message(STATUS "THIRDPARTY for ${_platform} ${PROCESSOR}: ${_tools}")
