# Copyright (c) 2002-present, OpenMS Inc. -- EKU Tuebingen, ETH Zurich, and FU Berlin
# SPDX-License-Identifier: BSD-3-Clause
#
# --------------------------------------------------------------------------
# $Maintainer: Timo Sachsenberg $
# $Authors: Timo Sachsenberg $
# --------------------------------------------------------------------------

## Run with 'cmake -P'. Matches the minimum the project requires.
cmake_minimum_required(VERSION 3.24 FATAL_ERROR)

### The published core: unpacks the OpenMS installer DEB (which installs into /usr) into
### PAYLOAD_DIR (its /usr becomes the root, as in an installation prefix; packaged from
### there by cmake/package.cmake) and copies that into the staging prefix. Staging again in
### the same build tree (e.g. another nightly) first removes the files of the earlier core
### from the staging prefix (cmake/unstage_payload.cmake), so none of them stays behind.
###
### Arguments:
###   DEB          the OpenMS installer DEB
###   PAYLOAD_DIR  where its prefix is unpacked to (what an earlier run unpacked there is
###                removed from the staging prefix first)
###   STAGE_DIR    the staging prefix

foreach(_required DEB PAYLOAD_DIR STAGE_DIR)
  if(NOT DEFINED ${_required})
    message(FATAL_ERROR "stage_core_deb.cmake: -D${_required}= is required")
  endif()
endforeach()

include("${CMAKE_CURRENT_LIST_DIR}/unstage_payload.cmake")
find_program(DPKG_DEB dpkg-deb REQUIRED)
dist_unstage_payload("${PAYLOAD_DIR}" "${STAGE_DIR}")
set(_unpacked "${PAYLOAD_DIR}.unpacked")
file(REMOVE_RECURSE "${_unpacked}")
execute_process(COMMAND "${DPKG_DEB}" -x "${DEB}" "${_unpacked}" COMMAND_ERROR_IS_FATAL ANY)
if(NOT IS_DIRECTORY "${_unpacked}/usr")
  message(FATAL_ERROR "The installer ${DEB} does not install into /usr")
endif()
file(RENAME "${_unpacked}/usr" "${PAYLOAD_DIR}")
file(REMOVE_RECURSE "${_unpacked}")

file(MAKE_DIRECTORY "${STAGE_DIR}")
## the contents of PAYLOAD_DIR (trailing slash), symbolic links as links
file(COPY "${PAYLOAD_DIR}/" DESTINATION "${STAGE_DIR}")
message(STATUS "Staged the published core ${DEB} in ${STAGE_DIR}")
