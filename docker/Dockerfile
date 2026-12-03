# Copyright (c) 2002-present, OpenMS Inc. -- EKU Tuebingen, ETH Zurich, and FU Berlin
# SPDX-License-Identifier: BSD-3-Clause
#
# The runtime image: Ubuntu 24.04 (the release the DEB is built on) with the distribution
# DEB installed, nothing else. The build context holds that one DEB:
#   docker build -f docker/Dockerfile -t openms-distribution <directory with the DEB>
FROM ubuntu:24.04
COPY *.deb /tmp/openms/
RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends /tmp/openms/*.deb \
 && rm -rf /var/lib/apt/lists/* /tmp/openms
