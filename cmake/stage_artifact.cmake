# Copyright (c) 2002-present, OpenMS Inc. -- EKU Tuebingen, ETH Zurich, and FU Berlin
# SPDX-License-Identifier: BSD-3-Clause
#
# --------------------------------------------------------------------------
# $Maintainer: Timo Sachsenberg $
# $Authors: Timo Sachsenberg $
# --------------------------------------------------------------------------

## Run with 'cmake -P'. Matches the minimum the project requires.
cmake_minimum_required(VERSION 3.24 FATAL_ERROR)

### An add-on taken as the runtime payload of its own CI (tools/ci/payload.py of the add-on,
### format 1): <component>-payload.tar.gz (files relative to the installation prefix) and
### <component>-payload.json (what they are and what they were built against).
###
### Before anything is staged, checks that
###   1. the tarball is the one the manifest pins (sha256) and the one its metadata names;
###   2. it is for this platform (operating system and processor);
###   3. it was built against exactly the staged core: the GNU build IDs of the core
###      libraries it links equal those of the libraries in the staging prefix (a build ID
###      names one link of a library and survives stripping, so the SDK and the installer
###      of one OpenMS build agree, and no other build does);
###   4. it contains exactly the files its metadata lists, with their checksums;
###   5. none of its files exists in the staging prefix already (no component overwrites
###      another one's file);
###   6. its tool registry registers no tool name that the staged registries already do.
### Then unpacks it into PAYLOAD_DIR (packaged from there by cmake/package.cmake) and copies
### it into the staging prefix. Staging again in the same build tree first removes what the
### earlier run staged (cmake/unstage_payload.cmake), so checks 5 and 6 see only the files
### and tools of the other components.
###
### Arguments:
###   NAME             the component (for messages)
###   ARTIFACT_DIR     the downloaded artifact: one *-payload.tar.gz and one *-payload.json
###   EXPECTED_SHA256  the sha256 of the tarball as the manifest pins it
###   PAYLOAD_DIR      where it is unpacked to (what an earlier run unpacked there is
###                    removed from the staging prefix first)
###   STAGE_DIR        the staging prefix
###   HOST_PROCESSOR   CMAKE_HOST_SYSTEM_PROCESSOR of the superbuild

foreach(_required NAME ARTIFACT_DIR EXPECTED_SHA256 PAYLOAD_DIR STAGE_DIR HOST_PROCESSOR)
  if(NOT DEFINED ${_required})
    message(FATAL_ERROR "stage_artifact.cmake: -D${_required}= is required")
  endif()
endforeach()

function(fail)
  string(JOIN "" _msg ${ARGN})
  message(FATAL_ERROR "${NAME}: ${_msg}")
endfunction()

include("${CMAKE_CURRENT_LIST_DIR}/unstage_payload.cmake")
find_program(READELF readelf REQUIRED)
## the GNU build ID of an ELF file, or empty
function(build_id out_var file)
  execute_process(COMMAND "${READELF}" -n "${file}" OUTPUT_VARIABLE _notes RESULT_VARIABLE _rc ERROR_QUIET)
  set(_id "")
  if(_rc EQUAL 0 AND _notes MATCHES "Build ID: *([0-9a-f]+)")
    set(_id "${CMAKE_MATCH_1}")
  endif()
  set(${out_var} "${_id}" PARENT_SCOPE)
endfunction()

## the tool names a registry file registers (first column of lines that are no comments)
function(registered_tools out_var file)
  file(STRINGS "${file}" _lines)
  set(_names)
  foreach(_line IN LISTS _lines)
    string(STRIP "${_line}" _trimmed)
    if(_trimmed STREQUAL "" OR _trimmed MATCHES "^#")
      continue()
    endif()
    string(REPLACE "\t" ";" _fields "${_trimmed}")
    list(GET _fields 0 _tool)
    list(APPEND _names "${_tool}")
  endforeach()
  set(${out_var} ${_names} PARENT_SCOPE)
endfunction()

#------------------------------------------------------------------------------
# 1. the pinned tarball, as its metadata names it
#------------------------------------------------------------------------------
file(GLOB _tarballs "${ARTIFACT_DIR}/*-payload.tar.gz")
file(GLOB _metas "${ARTIFACT_DIR}/*-payload.json")
list(LENGTH _tarballs _n_tar)
list(LENGTH _metas _n_meta)
if(NOT _n_tar EQUAL 1 OR NOT _n_meta EQUAL 1)
  fail("${ARTIFACT_DIR} holds ${_n_tar} payload tarballs and ${_n_meta} metadata files, expected one each")
endif()
file(SHA256 "${_tarballs}" _sha)
if(NOT _sha STREQUAL EXPECTED_SHA256)
  fail("the payload has sha256 ${_sha}, the manifest pins ${EXPECTED_SHA256}")
endif()
file(READ "${_metas}" _meta)
string(JSON _format GET "${_meta}" format)
if(NOT _format EQUAL 1)
  fail("payload format ${_format}, this distribution reads format 1")
endif()
string(JSON _meta_sha GET "${_meta}" payload sha256)
if(NOT _meta_sha STREQUAL _sha)
  fail("the metadata names a payload with sha256 ${_meta_sha}, the tarball has ${_sha}")
endif()

#------------------------------------------------------------------------------
# 2. this platform
#------------------------------------------------------------------------------
string(JSON _os GET "${_meta}" platform os)
string(JSON _arch GET "${_meta}" platform arch)
if(NOT _os STREQUAL CMAKE_HOST_SYSTEM_NAME OR NOT _arch STREQUAL HOST_PROCESSOR)
  fail("the payload is for ${_os} ${_arch}, this build is for ${CMAKE_HOST_SYSTEM_NAME} ${HOST_PROCESSOR}")
endif()

#------------------------------------------------------------------------------
# 3. built against exactly the staged core
#------------------------------------------------------------------------------
string(JSON _n_libs LENGTH "${_meta}" core build_ids)
if(_n_libs EQUAL 0)
  fail("the metadata records no build IDs of the core libraries")
endif()
math(EXPR _last "${_n_libs} - 1")
set(_mismatches)
foreach(_i RANGE ${_last})
  string(JSON _lib MEMBER "${_meta}" core build_ids ${_i})
  string(JSON _expected GET "${_meta}" core build_ids "${_lib}")
  set(_actual "(missing)")
  if(EXISTS "${STAGE_DIR}/${_lib}")
    file(REAL_PATH "${STAGE_DIR}/${_lib}" _real)
    build_id(_actual "${_real}")
  endif()
  if(NOT _actual STREQUAL _expected)
    list(APPEND _mismatches "${_lib}: built against ${_expected}, the staged core has ${_actual}")
  endif()
endforeach()
if(_mismatches)
  string(JOIN "\n  " _list ${_mismatches})
  fail("the payload was not built against the staged core:\n  ${_list}\n"
       "An add-on payload can only be combined with the core build it was built against: the core of "
       "the manifest must be that build (e.g. the published nightly whose SDK the add-on's CI used).")
endif()

#------------------------------------------------------------------------------
# 4. exactly the listed files
#------------------------------------------------------------------------------
## Only regular files (and directories) inside the prefix: listed before anything is
## extracted, so that no entry can write outside the directory it is unpacked to.
execute_process(COMMAND "${CMAKE_COMMAND}" -E tar tf "${_tarballs}"
                OUTPUT_VARIABLE _names RESULT_VARIABLE _rc_names)
execute_process(COMMAND "${CMAKE_COMMAND}" -E tar tvf "${_tarballs}"
                OUTPUT_VARIABLE _entries RESULT_VARIABLE _rc_entries)
if(NOT _rc_names EQUAL 0 OR NOT _rc_entries EQUAL 0)
  fail("cannot list the payload ${_tarballs}")
endif()
string(REGEX REPLACE "\n$" "" _names "${_names}")
string(REGEX REPLACE "\n$" "" _entries "${_entries}")
string(REPLACE ";" "\\;" _names "${_names}")
string(REPLACE ";" "\\;" _entries "${_entries}")
string(REPLACE "\n" ";" _names "${_names}")
string(REPLACE "\n" ";" _entries "${_entries}")
list(LENGTH _names _n_names)
list(LENGTH _entries _n_entries)
if(NOT _n_names EQUAL _n_entries)
  fail("cannot list the payload ${_tarballs} unambiguously (an entry name with a line break?)")
endif()
set(_bad_entries)
foreach(_name _entry IN ZIP_LISTS _names _entries)
  string(SUBSTRING "${_entry}" 0 1 _type)
  if(NOT _type MATCHES "^[-d]$" OR _name MATCHES "(^/|(^|/)\\.\\.(/|$))")
    list(APPEND _bad_entries "${_entry}")
  endif()
endforeach()
if(_bad_entries)
  string(JOIN "\n  " _list ${_bad_entries})
  fail("the payload holds entries that are no regular files inside the installation prefix:\n  ${_list}")
endif()

## what an earlier run of this step staged
dist_unstage_payload("${PAYLOAD_DIR}" "${STAGE_DIR}")

set(_unpacked "${PAYLOAD_DIR}.unpacked")
file(REMOVE_RECURSE "${_unpacked}")
file(ARCHIVE_EXTRACT INPUT "${_tarballs}" DESTINATION "${_unpacked}")
file(GLOB_RECURSE _present LIST_DIRECTORIES false RELATIVE "${_unpacked}" "${_unpacked}/*")
list(SORT _present)
string(JSON _n_files LENGTH "${_meta}" files)
math(EXPR _last "${_n_files} - 1")
set(_listed)
foreach(_i RANGE ${_last})
  string(JSON _path GET "${_meta}" files ${_i} path)
  string(JSON _expected GET "${_meta}" files ${_i} sha256)
  if(_path MATCHES "(^/|(^|/)\\.\\.(/|$))")
    fail("the metadata lists the file '${_path}' outside the installation prefix")
  endif()
  if(NOT EXISTS "${_unpacked}/${_path}" OR IS_SYMLINK "${_unpacked}/${_path}")
    fail("the payload lacks the listed file ${_path}")
  endif()
  file(SHA256 "${_unpacked}/${_path}" _actual)
  if(NOT _actual STREQUAL _expected)
    fail("${_path} has sha256 ${_actual}, the metadata lists ${_expected}")
  endif()
  list(APPEND _listed "${_path}")
endforeach()
list(SORT _listed)
if(NOT _present STREQUAL _listed)
  fail("the payload holds files its metadata does not list (or lists twice):\n  holds: ${_present}\n  lists: ${_listed}")
endif()

#------------------------------------------------------------------------------
# 5. nothing overwritten
#------------------------------------------------------------------------------
set(_conflicts)
foreach(_path IN LISTS _listed)
  if(EXISTS "${STAGE_DIR}/${_path}" OR IS_SYMLINK "${STAGE_DIR}/${_path}")
    list(APPEND _conflicts "${_path}")
  endif()
endforeach()
if(_conflicts)
  string(JOIN "\n  " _list ${_conflicts})
  fail("files another component installed already:\n  ${_list}")
endif()

#------------------------------------------------------------------------------
# 6. no tool name registered twice
#------------------------------------------------------------------------------
set(_staged_tools)
file(GLOB _staged_registries "${STAGE_DIR}/share/OpenMS/TOOLS/*.tsv")
foreach(_registry IN LISTS _staged_registries)
  registered_tools(_tools "${_registry}")
  list(APPEND _staged_tools ${_tools})
endforeach()
set(_duplicates)
file(GLOB _own_registries "${_unpacked}/share/OpenMS/TOOLS/*.tsv")
foreach(_registry IN LISTS _own_registries)
  registered_tools(_tools "${_registry}")
  foreach(_tool IN LISTS _tools)
    if(_tool IN_LIST _staged_tools)
      list(APPEND _duplicates "${_tool}")
    endif()
    list(APPEND _staged_tools "${_tool}")
  endforeach()
endforeach()
if(_duplicates)
  string(JOIN ", " _list ${_duplicates})
  fail("registers tools that are registered already: ${_list}. ToolHandler rejects a name registered "
       "twice, which stops every TOPP tool from starting.")
endif()

#------------------------------------------------------------------------------
# stage
#------------------------------------------------------------------------------
file(RENAME "${_unpacked}" "${PAYLOAD_DIR}")
file(COPY "${PAYLOAD_DIR}/" DESTINATION "${STAGE_DIR}")
string(JSON _tool_commit ERROR_VARIABLE _e GET "${_meta}" tool commit)
string(JSON _run ERROR_VARIABLE _e GET "${_meta}" run)
message(STATUS "${NAME}: staged the payload ${_sha} (tool commit ${_tool_commit}, built in ${_run}) in ${STAGE_DIR}")
