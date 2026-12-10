FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
    bash \
    bc \
    bison \
    ca-certificates \
    clang \
    cpio \
    curl \
    dosfstools \
    e2fsprogs \
    flex \
    gcc-aarch64-linux-gnu \
    libc6-dev-arm64-cross \
    git \
    gzip \
    kmod \
    libelf-dev \
    libssl-dev \
    lld \
    llvm \
    make \
    pigz \
    python3 \
    python3-yaml \
    qemu-utils \
    tar \
    util-linux \
    zstd \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /workspace
