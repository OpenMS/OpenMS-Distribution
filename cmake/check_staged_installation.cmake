# Copyright (c) 2002-present, OpenMS Inc. -- EKU Tuebingen, ETH Zurich, and FU Berlin
# SPDX-License-Identifier: BSD-3-Clause
#
# --------------------------------------------------------------------------
# $Maintainer: Timo Sachsenberg $
# $Authors: Timo Sachsenberg $
# --------------------------------------------------------------------------

## Run with 'cmake -P'. Matches the minimum the project requires.
cmake_minimum_required(VERSION 3.24 FATAL_ERROR)

### Checks the staged installation of the core and all add-ons as a whole, as a user gets
### it from the combined package (each add-on's own tests ran before it was installed, with
### the tool registry of its build tree):
###
###  1. share/OpenMS/TOOLS holds the registries of all components, and together they
###     register every tool name once: ToolHandler stops every tool on a duplicate.
###  2. Every registered tool is in bin/.
###  3. Every registered tool starts from the installation without help: -write_ini with
###     a clean environment (no OPENMS_TOOL_REGISTRY_PATH, no OPENMS_DATA_PATH), so libOpenMS
###     has to find the shared data and the registries of the add-ons by itself.
###
### Arguments:
###   STAGE_DIR    the staging prefix
###   SCRATCH_DIR  a directory for the written INI files

foreach(_required STAGE_DIR SCRATCH_DIR)
  if(NOT DEFINED ${_required})
    message(FATAL_ERROR "check_staged_installation.cmake: -D${_required}= is required")
  endif()
endforeach()

set(_registry_dir "${STAGE_DIR}/share/OpenMS/TOOLS")
file(GLOB _registries "${_registry_dir}/*.tsv")
if(NOT _registries)
  message(FATAL_ERROR "No tool registry in ${_registry_dir}: was the core installed into the staging prefix?")
endif()

#------------------------------------------------------------------------------
# 1. one registration per name
#------------------------------------------------------------------------------
set(_tools)
foreach(_registry IN LISTS _registries)
  get_filename_component(_registry_name "${_registry}" NAME)
  file(STRINGS "${_registry}" _lines)
  set(_count 0)
  foreach(_line IN LISTS _lines)
    if(_line MATCHES "^#" OR _line STREQUAL "")
      continue()
    endif()
    string(REPLACE "\t" ";" _fields "${_line}")
    list(GET _fields 0 _name)
    if(_name IN_LIST _tools)
      message(FATAL_ERROR "The tool '${_name}' is registered twice (again in ${_registry_name}). "
                          "ToolHandler throws on a duplicate name, which stops every TOPP tool from starting: "
                          "the core of this distribution still contains a tool that an add-on provides, or "
                          "two add-ons provide the same tool.")
    endif()
    list(APPEND _tools "${_name}")
    math(EXPR _count "${_count} + 1")
  endforeach()
  message(STATUS "${_registry_name}: ${_count} tools")
endforeach()
list(LENGTH _tools _tool_count)

#------------------------------------------------------------------------------
# 2. and 3. every registered tool is installed and starts
#------------------------------------------------------------------------------
if(CMAKE_HOST_WIN32)
  set(_exe ".exe")
else()
  set(_exe "")
endif()
file(REMOVE_RECURSE "${SCRATCH_DIR}")
file(MAKE_DIRECTORY "${SCRATCH_DIR}")

set(_failed)
foreach(_tool IN LISTS _tools)
  set(_binary "${STAGE_DIR}/bin/${_tool}${_exe}")
  if(NOT EXISTS "${_binary}")
    list(APPEND _failed "${_tool} (registered, but ${_binary} is missing)")
    continue()
  endif()
  ## a clean environment: only what a user of the package has. The GUI tools need no display.
  execute_process(
    COMMAND ${CMAKE_COMMAND} -E env --unset=OPENMS_TOOL_REGISTRY_PATH --unset=OPENMS_TTD_INTERNAL_PATH
                                    --unset=OPENMS_DATA_PATH QT_QPA_PLATFORM=offscreen
            "${_binary}" -write_ini "${SCRATCH_DIR}/${_tool}.ini"
    RESULT_VARIABLE _result
    OUTPUT_VARIABLE _output
    ERROR_VARIABLE _output
    TIMEOUT 120)
  if(NOT _result EQUAL 0 OR NOT EXISTS "${SCRATCH_DIR}/${_tool}.ini")
    string(STRIP "${_output}" _output)
    list(APPEND _failed "${_tool} (-write_ini: ${_result}): ${_output}")
  endif()
endforeach()

if(_failed)
  list(JOIN _failed "\n  " _list)
  message(FATAL_ERROR "Tools of the staged installation that do not start:\n  ${_list}")
endif()
message(STATUS "All ${_tool_count} registered tools are installed and start from the staged installation.")
