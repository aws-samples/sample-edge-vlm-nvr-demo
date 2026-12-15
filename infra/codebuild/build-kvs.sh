#!/bin/bash
# Runs *inside* the ubuntu:22.04 container started by buildspec.yml.
# Builds KVS Producer SDK + deps, stages runtime .so files to /out/.
set -eux

export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq --no-install-recommends \
  build-essential cmake git pkg-config \
  m4 autoconf automake libtool flex bison \
  libssl-dev libcurl4-openssl-dev liblog4cplus-dev \
  libgstreamer1.0-dev libgstreamer-plugins-base1.0-dev \
  gstreamer1.0-tools gstreamer1.0-plugins-base \
  gstreamer1.0-plugins-good gstreamer1.0-plugins-bad \
  gstreamer1.0-plugins-ugly gstreamer1.0-libav \
  ca-certificates curl

git clone --depth 1 --recursive \
  https://github.com/awslabs/amazon-kinesis-video-streams-producer-sdk-cpp.git /opt/kvs-sdk

mkdir -p /opt/kvs-sdk/build
cd /opt/kvs-sdk/build
cmake -DBUILD_GSTREAMER_PLUGIN=TRUE -DBUILD_DEPENDENCIES=TRUE ..
make -j"$(nproc)"

cp libgstkvssink.so /out/libgstkvssink.so

mkdir -p /tmp/collect
cp libKinesisVideoProducer.so /tmp/collect/ 2>/dev/null || true
cp libcproducer.so.*          /tmp/collect/ 2>/dev/null || true
cp libkvsCommonCurl.so.*      /tmp/collect/ 2>/dev/null || true

find /opt/kvs-sdk/open-source -name "*.so*" -not -name "*-dev*" -exec cp --preserve=links {} /tmp/collect/ \; 2>/dev/null || true
find /opt/kvs-sdk/build/dependency -name "*.so*" -not -name "*-dev*" -exec cp --preserve=links {} /tmp/collect/ \; 2>/dev/null || true

echo "-- collected .so files:"
ls /tmp/collect/

( cd /tmp/collect && tar czf /out/kvs-libs.tar.gz . )
ls -lh /out/
