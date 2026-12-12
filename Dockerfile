# AgenticECO reproducible environment.
# Builds the pinned TaiWei engine (ORFS-Research + OpenROAD) and installs the
# AgenticECO runtime on top.  Clone with --recurse-submodules first; the
# submodule pin (third_party/TaiWei @ a73758a) is what the paper ran.
FROM ubuntu:22.04

ARG DEBIAN_FRONTEND=noninteractive
ARG BUILD_THREADS=8

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential ca-certificates git python3 python3-pip sudo \
        tcl-dev tk-dev libyaml-cpp-dev time \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/agenticeco
COPY . .

# 1) Engine host dependencies, installed the way the engine's own Docker
#    recipe does it: package-manager dependencies, then the common ones.
RUN test -f third_party/TaiWei/ORFS-Research/etc/DependencyInstaller.sh \
      || { echo "third_party/TaiWei is empty — clone with --recurse-submodules"; exit 1; } \
    && cd third_party/TaiWei/ORFS-Research \
    && ./etc/DependencyInstaller.sh -base \
    && ./etc/DependencyInstaller.sh -common

# 2) Build the pinned OpenROAD from the engine tree (installs under
#    third_party/TaiWei/ORFS-Research/tools/install, the location every
#    adapter runner expects via TAIWEI_ROOT).
RUN cd third_party/TaiWei/ORFS-Research \
    && ./build_openroad.sh --local --threads ${BUILD_THREADS}

# 3) AgenticECO runtime (stdlib-only; vision extra pulls numpy/Pillow).
RUN pip3 install --no-cache-dir -e .[vision]

ENV TAIWEI_ROOT=/opt/agenticeco/third_party/TaiWei \
    PYTHONPATH=/opt/agenticeco

# Sanity: offline tests + preflight must pass in the built image.
RUN python3 -m unittest discover -s tests \
    && python3 scripts/check_setup.py

CMD ["/bin/bash"]
