#!/bin/sh
# Launcher for the optional Dante receiver under libreecho-local.
set -eu
cd "$(dirname "$0")"

if [ ! -r ./receiver.env ] || [ ! -x ./inferno2pipe ] || [ ! -x ./dante-rx-pcm ]; then
    echo "dante-rx: receiver.env or receiver executables missing" >&2
    exit 1
fi

. ./receiver.env
: "${INFERNO_NAME:?set the receiver name in receiver.env}"
: "${INFERNO_BIND_IP:?set the local Dante IPv4 address in receiver.env}"
: "${INFERNO_CLOCK_PATH:?set the PTP clock path in receiver.env}"
if [ ! -S "$INFERNO_CLOCK_PATH" ] && [ ! -c "$INFERNO_CLOCK_PATH" ]; then
    echo "dante-rx: PTP clock not available" >&2
    exit 1
fi

sink=/run/libreecho-audio/dante-media.pcm
if [ ! -p "$sink" ]; then
    echo "dante-rx: LibreEcho audio engine does not expose a Dante bus" >&2
    exit 1
fi

export INFERNO_NAME INFERNO_BIND_IP INFERNO_CLOCK_PATH
export INFERNO_RX_LATENCY_NS="${INFERNO_RX_LATENCY_NS:-20000000}"
export INFERNO_SAMPLE_RATE=48000
export RUST_LOG="${RUST_LOG:-warn}"
./inferno2pipe -c 2 -o /dev/stdout | ./dante-rx-pcm "$sink"
