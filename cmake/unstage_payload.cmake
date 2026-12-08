# Copyright (c) 2002-present, OpenMS Inc. -- EKU Tuebingen, ETH Zurich, and FU Berlin
# SPDX-License-Identifier: BSD-3-Clause
#
# --------------------------------------------------------------------------
# $Maintainer: Timo Sachsenberg $
# $Authors: Timo Sachsenberg $
# --------------------------------------------------------------------------

### Included by the staging scripts (cmake/stage_core_deb.cmake, cmake/stage_artifact.cmake)
### so that staging a component again in the same build tree (a new pin, a package type
### added later, an earlier component staged again) starts from a staging prefix without
### that component.

## Removes from <stage_dir> what an earlier run staged from <payload_dir> (the tree that run
## copied into the staging prefix), then <payload_dir> itself. A staged file is removed only
## while it is still the one that was copied (same content, or the same target of a symbolic
## link), so a file of another component is never removed.
function(dist_unstage_payload payload_dir stage_dir)
  if(NOT IS_DIRECTORY "${payload_dir}")
    return()
  endif()
  file(GLOB_RECURSE _previous LIST_DIRECTORIES false RELATIVE "${payload_dir}" "${payload_dir}/*")
  set(_removed 0)
  foreach(_path IN LISTS _previous)
    set(_old "${payload_dir}/${_path}")
    set(_staged "${stage_dir}/${_path}")
    if(IS_SYMLINK "${_old}")
      if(IS_SYMLINK "${_staged}")
        file(READ_SYMLINK "${_old}" _old_target)
        file(READ_SYMLINK "${_staged}" _staged_target)
        if(_old_target STREQUAL _staged_target)
          file(REMOVE "${_staged}")
          math(EXPR _removed "${_removed} + 1")
        endif()
      endif()
    elseif(EXISTS "${_staged}" AND NOT IS_SYMLINK "${_staged}" AND NOT IS_DIRECTORY "${_staged}")
      file(SHA256 "${_old}" _old_sha)
      file(SHA256 "${_staged}" _staged_sha)
      if(_old_sha STREQUAL _staged_sha)
        file(REMOVE "${_staged}")
        math(EXPR _removed "${_removed} + 1")
      endif()
    endif()
  endforeach()
  ## then the directories of the earlier payload that are empty now, the deepest first (a
  ## path sorts after its parent): a path that is a directory in the earlier payload and a
  ## file in the new one is no longer in the way, while a directory that still holds files
  ## of another component stays
  file(GLOB_RECURSE _previous_dirs LIST_DIRECTORIES true RELATIVE "${payload_dir}" "${payload_dir}/*")
  list(SORT _previous_dirs)
  list(REVERSE _previous_dirs)
  foreach(_path IN LISTS _previous_dirs)
    set(_staged "${stage_dir}/${_path}")
    if(IS_DIRECTORY "${payload_dir}/${_path}" AND NOT IS_SYMLINK "${payload_dir}/${_path}"
       AND IS_DIRECTORY "${_staged}" AND NOT IS_SYMLINK "${_staged}")
      file(GLOB _content LIST_DIRECTORIES true "${_staged}/*" "${_staged}/.*")
      if(NOT _content)
        file(REMOVE_RECURSE "${_staged}")   # empty
      endif()
    endif()
  endforeach()
  file(REMOVE_RECURSE "${payload_dir}")
  if(_removed GREATER 0)
    message(STATUS "Removed ${_removed} files of the earlier staging of ${payload_dir} from ${stage_dir}")
  endif()
endfunction()
