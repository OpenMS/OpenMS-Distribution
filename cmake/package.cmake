# Copyright (c) 2002-present, OpenMS Inc. -- EKU Tuebingen, ETH Zurich, and FU Berlin
# SPDX-License-Identifier: BSD-3-Clause
#
# --------------------------------------------------------------------------
# $Maintainer: Timo Sachsenberg $
# $Authors: Timo Sachsenberg $
# --------------------------------------------------------------------------

#------------------------------------------------------------------------------
# The combined package of the core and all add-ons (target 'package', or cpack in the
# build directory). It is assembled from the install components of the build trees of
# the components (CPACK_INSTALL_CMAKE_PROJECTS), listed per component in manifest.json
# ('packaged_components'), after each was reconfigured with a package type (see
# CMakeLists.txt). Nothing is rebuilt here.
#------------------------------------------------------------------------------

## The installation prefix of the package: /usr for the DEB (as the packages of the single
## components), the root of the tarball otherwise. Set explicitly, because the trees below
## (CPACK_INSTALLED_DIRECTORIES) are placed relative to the root of the package, not to
## this prefix as the install components are.
if(DIST_PACKAGE_TYPE STREQUAL "deb")
  set(CPACK_PACKAGING_INSTALL_PREFIX "/usr")
  set(_dist_tree_destination "usr")
else()
  set(CPACK_PACKAGING_INSTALL_PREFIX "/")
  set(_dist_tree_destination ".")
endif()

## Components built here: their install components (manifest: packaged_components).
## The published core and the payloads of add-ons: their unpacked trees, which are laid out
## as an installation prefix.
set(CPACK_INSTALL_CMAKE_PROJECTS)
set(CPACK_INSTALLED_DIRECTORIES)
foreach(_id IN LISTS DIST_COMPONENTS)
  if(DIST_${_id}_MODE STREQUAL "source")
    foreach(_component IN LISTS DIST_${_id}_PACKAGED_COMPONENTS)
      list(APPEND CPACK_INSTALL_CMAKE_PROJECTS
           "${PROJECT_BINARY_DIR}/${_id}/build" "${DIST_${_id}_NAME}" "${_component}" "/")
    endforeach()
  else()
    list(APPEND CPACK_INSTALLED_DIRECTORIES "${DIST_${_id}_PAYLOAD_DIR}" "${_dist_tree_destination}")
  endif()
endforeach()

set(CPACK_PACKAGE_NAME "OpenMS")
set(CPACK_PACKAGE_VENDOR "OpenMS.de")
set(CPACK_PACKAGE_VERSION "${DIST_VERSION}")
set(CPACK_PACKAGE_DESCRIPTION_SUMMARY "OpenMS with its add-ons, for LC/MS data management and analysis")
set(CPACK_RESOURCE_FILE_LICENSE "${PROJECT_SOURCE_DIR}/LICENSE")
set(CPACK_STRIP_FILES TRUE)

## The names of the components, for the package description
set(_component_names)
foreach(_id IN LISTS DIST_COMPONENTS)
  list(APPEND _component_names "${DIST_${_id}_NAME}")
endforeach()
list(JOIN _component_names ", " _component_names)

## Read by cpack (CPACK_PROJECT_CONFIG_FILE): the full version string of a core built here is
## only known once the core is configured, i.e. after this project was; that of a published
## core is known now (its SDK).
set(CPACK_DIST_CORE_BINARY_DIR "${PROJECT_BINARY_DIR}/${DIST_CORE}/build")
set(CPACK_DIST_CORE_FULLSTRING "${DIST_CORE_FULLSTRING}")
## the packages of the single components, which the combined one provides, replaces and
## conflicts with (manifest: deb_package)
set(CPACK_DIST_DEB_PACKAGES)
foreach(_id IN LISTS DIST_COMPONENTS)
  list(APPEND CPACK_DIST_DEB_PACKAGES "${DIST_${_id}_DEB_PACKAGE}")
endforeach()
## this project enables no language, so CMAKE_SYSTEM_PROCESSOR is not set; the packages are
## built on the machine they are for
set(CPACK_DIST_PROCESSOR "${CMAKE_HOST_SYSTEM_PROCESSOR}")
set(CPACK_PROJECT_CONFIG_FILE "${PROJECT_SOURCE_DIR}/cmake/cpack_project_config.cmake")

## Empty RUNPATH entries left by packaging without relinking (the script explains them)
list(APPEND CPACK_PRE_BUILD_SCRIPTS "${PROJECT_SOURCE_DIR}/cmake/cpack_clean_runpath.cmake")

if(DIST_PACKAGE_TYPE STREQUAL "deb")
  set(CPACK_GENERATOR "DEB")
  ## One package for the core and its add-ons. It contains the files of the packages of the
  ## single components (openms, openms-gui, ...), so it provides, replaces and conflicts with
  ## them (added with their versions in cmake/cpack_project_config.cmake).
  set(CPACK_DEBIAN_PACKAGE_NAME "openms-distribution")
  set(CPACK_DEBIAN_PACKAGE_MAINTAINER "OpenMS Inc <info@openms.de>")
  set(CPACK_DEBIAN_PACKAGE_SECTION "science")
  set(CPACK_DEBIAN_PACKAGE_PRIORITY "optional")
  set(CPACK_DEBIAN_PACKAGE_HOMEPAGE "https://www.openms.de")
  set(CPACK_DEBIAN_ARCHIVE_TYPE "gnutar")
  ## The libraries of the distribution (Qt for the GUI, ...) as dpkg-shlibdeps derives them;
  ## libOpenMS and its bundled vcpkg libraries are part of the package.
  set(CPACK_DEBIAN_PACKAGE_SHLIBDEPS ON)
  set(CPACK_DEBIAN_PACKAGE_DEBUG ON)
  ## the pre-t64 names of renamed library packages as alternatives (see the script)
  list(APPEND CPACK_POST_BUILD_SCRIPTS "${PROJECT_SOURCE_DIR}/cmake/cpack_deb_t64_dependencies.cmake")
  set(CPACK_PACKAGE_DESCRIPTION "OpenMS is a package for LC/MS data management and analysis.
This package contains OpenMS together with its add-ons (${_component_names}),
built against each other: the OpenMS library, the TOPP tools, the graphical
applications and the add-on tools.")
else()
  set(CPACK_GENERATOR "TGZ")
  set(CPACK_INCLUDE_TOPLEVEL_DIRECTORY ON)
endif()

include(CPack)
