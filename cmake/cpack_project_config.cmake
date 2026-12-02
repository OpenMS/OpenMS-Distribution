# Copyright (c) 2002-present, OpenMS Inc. -- EKU Tuebingen, ETH Zurich, and FU Berlin
# SPDX-License-Identifier: BSD-3-Clause
#
# --------------------------------------------------------------------------
# $Maintainer: Timo Sachsenberg $
# $Authors: Timo Sachsenberg $
# --------------------------------------------------------------------------

## Read by cpack (CPACK_PROJECT_CONFIG_FILE, cmake/package.cmake) when it builds the combined
## package: the version strings come from the configured core, which this project only
## builds after its own configure step.

if(CPACK_DIST_CORE_FULLSTRING)
  ## a published core
  set(_fullstring "${CPACK_DIST_CORE_FULLSTRING}")
elseif(EXISTS "${CPACK_DIST_CORE_BINARY_DIR}/CMakeCache.txt")
  file(STRINGS "${CPACK_DIST_CORE_BINARY_DIR}/CMakeCache.txt" _fullstring_line
       REGEX "^CF_OPENMS_PACKAGE_VERSION_FULLSTRING:")
  string(REGEX REPLACE "^[^=]*=" "" _fullstring "${_fullstring_line}")
endif()
if(NOT _fullstring)
  set(_fullstring "${CPACK_PACKAGE_VERSION}")
endif()

if((DEFINED ENV{CPACK_PACKAGE_FILE_NAME}) AND (NOT "$ENV{CPACK_PACKAGE_FILE_NAME}" STREQUAL ""))
  set(CPACK_PACKAGE_FILE_NAME "$ENV{CPACK_PACKAGE_FILE_NAME}")
elseif(CPACK_GENERATOR STREQUAL "DEB")
  set(CPACK_PACKAGE_FILE_NAME "OpenMS-Distribution-${_fullstring}-Debian-Linux-${CPACK_DIST_PROCESSOR}")
else()
  set(CPACK_PACKAGE_FILE_NAME "OpenMS-Distribution-${_fullstring}-${CPACK_SYSTEM_NAME}-${CPACK_DIST_PROCESSOR}")
endif()

if(CPACK_GENERATOR STREQUAL "DEB")
  ## The control version as the packages of the components have it: a build from anything
  ## but a release carries its prerelease identifier after a '~' (sorted below the release).
  string(REGEX REPLACE "^${CPACK_PACKAGE_VERSION}(-pre-)?" "" _prerelease "${_fullstring}")
  set(CPACK_DEBIAN_PACKAGE_VERSION "${CPACK_PACKAGE_VERSION}")
  if(_prerelease)
    string(REGEX REPLACE "[^A-Za-z0-9.+~]" "." _prerelease "${_prerelease}")
    set(CPACK_DEBIAN_PACKAGE_VERSION "${CPACK_PACKAGE_VERSION}~${_prerelease}")
  endif()
  set(_provides)
  foreach(_package IN LISTS CPACK_DIST_DEB_PACKAGES)
    list(APPEND _provides "${_package} (= ${CPACK_DEBIAN_PACKAGE_VERSION})")
  endforeach()
  string(JOIN ", " CPACK_DEBIAN_PACKAGE_PROVIDES ${_provides})
  string(JOIN ", " CPACK_DEBIAN_PACKAGE_CONFLICTS ${CPACK_DIST_DEB_PACKAGES})
  string(JOIN ", " CPACK_DEBIAN_PACKAGE_REPLACES ${CPACK_DIST_DEB_PACKAGES})
endif()
