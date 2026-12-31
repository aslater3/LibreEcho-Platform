#!/bin/bash
set -eu
cd "$(dirname "$0")"/discovery
export CARGO_TARGET_AARCH64_UNKNOWN_LINUX_MUSL_LINKER="$(rustc --print sysroot)/lib/rustlib/x86_64-unknown-linux-gnu/bin/rust-lld"
cargo build --locked --release --target aarch64-unknown-linux-musl
install -m755 target/aarch64-unknown-linux-musl/release/octave-discovery ../root/usr/bin/