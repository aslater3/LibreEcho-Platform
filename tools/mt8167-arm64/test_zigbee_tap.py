#!/usr/bin/env python3
"""Host tests for the passive Zigbee map in lidar-efr32 (efr32/zigbee_tap.h).

NCP-to-host traffic is synthesised here: EZSP frames are ASH-encoded
(randomised, CRC'd and byte-stuffed) exactly as the EFR32 sends them, then
decoded by `lidar-efr32 tap-decode`.  The encoder was checked against frames
captured from a stock Lidar NCP (EmberZNet 6.5.3, EZSP 7).  The bridge test
checks that the tap never alters the relayed bytes and writes the map file.
"""
from __future__ import annotations

import json
import os
import select
import shutil
import socket
import stat
import struct
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "efr32" / "lidar-efr32.c"

COORD = bytes.fromhex("1122334455667788")        # little-endian on the wire
LAMP = bytes.fromhex("e4f4310209 5e1e00".replace(" ", ""))
SENSOR = bytes.fromhex("0102030405060708")


def ieee_text(wire: bytes) -> str:
    return ":".join(f"{b:02x}" for b in reversed(wire))


def crc16(data: bytes) -> int:
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def randomise(data: bytes) -> bytes:
    out, value = bytearray(), 0x42
    for byte in data:
        out.append(byte ^ value)
        value = (value >> 1) ^ 0xB8 if value & 1 else value >> 1
    return bytes(out)


def stuff(data: bytes) -> bytes:
    out = bytearray()
    for byte in data:
        if byte in (0x7E, 0x7D, 0x11, 0x13, 0x18, 0x1A):
            out += bytes([0x7D, byte ^ 0x20])
        else:
            out.append(byte)
    return bytes(out)


def ash(ezsp: bytes, frame_number: int = 0) -> bytes:
    body = bytes([frame_number << 4]) + randomise(ezsp)
    return stuff(body + crc16(body).to_bytes(2, "big")) + b"\x7e"


def response(frame_id: int, params: bytes, protocol: int = 7, seq: int = 1) -> bytes:
    if protocol >= 8:
        return bytes([seq, 0x80, 0x01]) + struct.pack("<H", frame_id) + params
    return bytes([seq, 0x80, 0xFF, 0x00, frame_id]) + params


def version(protocol: int = 7, stack: int = 0x6530) -> bytes:
    return ash(bytes([0, 0x80, 0x00, protocol, 2]) + struct.pack("<H", stack))


def aps(profile: int, cluster: int) -> bytes:
    return struct.pack("<HHBBHHB", profile, cluster, 1, 1, 0, 0, 7)


def incoming(sender: int, profile: int, cluster: int, message: bytes, lqi: int = 200,
             rssi: int = -60, protocol: int = 7, eui: bytes = bytes(8)) -> bytes:
    if protocol >= 14:
        info = struct.pack("<H", sender) + eui + struct.pack("<BBBbI", 0xFF, 0xFF, lqi, rssi, 0)
    else:
        info = struct.pack("<BbHBB", lqi, rssi, sender, 0xFF, 0xFF)
    params = b"\x00" + aps(profile, cluster) + info + bytes([len(message)]) + message
    return ash(response(0x45, params, protocol))


def lqi_entry(eui: bytes, nwk: int, kind: int, relation: int, lqi: int) -> bytes:
    return bytes(8) + eui + struct.pack("<HBBBB", nwk, kind | (1 << 2) | (relation << 4), 0, 1, lqi)


@unittest.skipUnless(shutil.which("gcc"), "needs a host C compiler")
class ZigbeeTapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.binary = Path(cls.tmp.name) / "lidar-efr32"
        subprocess.run(["gcc", "-Wall", "-Wextra", "-Werror", "-O2", "-o",
                        str(cls.binary), str(SOURCE)], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def decode(self, data: bytes) -> dict:
        result = subprocess.run([str(self.binary), "tap-decode"], input=data,
                                capture_output=True, timeout=10, check=True)
        return json.loads(result.stdout)

    def node(self, doc: dict, nwk: str) -> dict:
        for node in doc["nodes"]:
            if node["nwk"] == nwk:
                return node
        self.fail(f"{nwk} missing from {doc['nodes']}")

    def test_empty_input_is_just_the_coordinator(self):
        doc = self.decode(b"")
        self.assertEqual(doc["format"], 1)
        self.assertEqual([n["type"] for n in doc["nodes"]], ["coordinator"])
        self.assertEqual(doc["links"], [])

    def test_version_and_coordinator_address(self):
        doc = self.decode(version() + ash(response(0x26, COORD)))
        self.assertEqual(doc["ezsp"], 7)
        self.assertEqual(doc["stack"], "6.5.3.0")
        self.assertEqual(self.node(doc, "0x0000")["ieee"], ieee_text(COORD))

    def test_own_frames_do_not_give_the_coordinator_a_link_quality(self):
        # Seen on a real Lidar: the NCP passes the host frames from 0x0000
        # with LQI 255 / RSSI 0.
        doc = self.decode(version() + incoming(0x0000, 0x0000, 0x8031, b"\x01\x00", lqi=255, rssi=0))
        coordinator = self.node(doc, "0x0000")
        self.assertEqual(coordinator["type"], "coordinator")
        self.assertNotIn("lqi", coordinator)
        self.assertNotIn("rssi", coordinator)

    def test_device_announce_and_last_hop(self):
        annce = bytes([5]) + struct.pack("<H", 0x9772) + LAMP + bytes([0x8E])
        doc = self.decode(version() + incoming(0x9772, 0x0000, 0x0013, annce, lqi=255, rssi=-33))
        lamp = self.node(doc, "0x9772")
        self.assertEqual(lamp["ieee"], ieee_text(LAMP))
        self.assertEqual(lamp["type"], "router")
        self.assertEqual((lamp["lqi"], lamp["rssi"]), (255, -33))
        self.assertFalse(lamp["left"])

    def test_basic_cluster_strings(self):
        zcl = bytes([0x18, 9, 0x01]) + struct.pack("<HBB", 0x0004, 0, 0x42) + b"\x09Computime"
        zcl += struct.pack("<HB", 0x0007, 0x86)                       # unsupported: no value
        zcl += struct.pack("<HBB", 0x0005, 0, 0x42) + b"\x05SLP2b"
        doc = self.decode(version() + incoming(0x9772, 0x0104, 0x0000, zcl))
        lamp = self.node(doc, "0x9772")
        self.assertEqual((lamp["manufacturer"], lamp["model"]), ("Computime", "SLP2b"))

    def test_hostile_strings_are_sanitised(self):
        zcl = bytes([0x18, 9, 0x0A]) + struct.pack("<HB", 0x0005, 0x42) + b"\x06a\"b\\c\x01"
        doc = self.decode(version() + incoming(0x1234, 0x0104, 0x0000, zcl))
        self.assertEqual(self.node(doc, "0x1234")["model"], "a?b?c?")

    def test_neighbour_table_links_and_rescan(self):
        table = bytes([1, 0, 2, 0, 2]) + lqi_entry(COORD, 0x0000, 0, 2, 180) \
            + lqi_entry(SENSOR, 0x4321, 2, 1, 90)
        doc = self.decode(version() + incoming(0x9772, 0x0000, 0x8031, table))
        links = {(l["from"], l["to"]): l for l in doc["links"]}
        self.assertEqual(links[("0x9772", "0x0000")]["lqi"], 180)
        self.assertEqual(links[("0x9772", "0x4321")]["relation"], 1)
        self.assertEqual(self.node(doc, "0x4321")["type"], "end_device")
        self.assertEqual(self.node(doc, "0x9772")["type"], "router")
        # A new scan from the same router replaces its old table.
        rescan = bytes([2, 0, 1, 0, 1]) + lqi_entry(COORD, 0x0000, 0, 2, 120)
        doc = self.decode(version() + incoming(0x9772, 0x0000, 0x8031, table)
                          + incoming(0x9772, 0x0000, 0x8031, rescan))
        self.assertEqual([(l["from"], l["to"], l["lqi"]) for l in doc["links"]],
                         [("0x9772", "0x0000", 120)])

    def test_route_record(self):
        params = struct.pack("<H", 0x4321) + SENSOR + struct.pack("<BbB", 140, -70, 2) \
            + struct.pack("<HH", 0x9772, 0x2222)
        doc = self.decode(version() + ash(response(0x59, params)))
        sensor = self.node(doc, "0x4321")
        self.assertEqual(sensor["route"], ["0x9772", "0x2222"])
        self.assertEqual(sensor["ieee"], ieee_text(SENSOR))
        direct = struct.pack("<H", 0x5555) + LAMP + struct.pack("<BbB", 230, -40, 0)
        doc = self.decode(version() + ash(response(0x59, direct)))
        self.assertEqual(self.node(doc, "0x5555")["route"], [])
        self.assertEqual(self.node(doc, "0x5555")["lqi"], 230)

    def test_leave_and_rejoin_with_a_new_address(self):
        join = struct.pack("<H", 0x4321) + SENSOR + bytes([1, 0]) + struct.pack("<H", 0)
        leave = struct.pack("<H", 0x4321) + SENSOR + bytes([2, 0]) + struct.pack("<H", 0)
        doc = self.decode(version() + ash(response(0x24, join)) + ash(response(0x24, leave)))
        self.assertTrue(self.node(doc, "0x4321")["left"])
        rejoin = struct.pack("<H", 0x6666) + SENSOR + bytes([3, 0]) + struct.pack("<H", 0)
        doc = self.decode(version() + ash(response(0x24, join)) + ash(response(0x24, rejoin)))
        sensors = [n for n in doc["nodes"] if n["ieee"] == ieee_text(SENSOR)]
        self.assertEqual([(n["nwk"], n["left"]) for n in sensors], [("0x6666", False)])

    def test_child_join_links_to_the_coordinator(self):
        params = bytes([0, 1]) + struct.pack("<H", 0x7777) + SENSOR + bytes([4])
        doc = self.decode(version() + ash(response(0x23, params)))
        self.assertEqual(self.node(doc, "0x7777")["type"], "end_device")
        self.assertEqual([(l["from"], l["to"]) for l in doc["links"]], [("0x0000", "0x7777")])
        gone = bytes([0, 0]) + struct.pack("<H", 0x7777) + SENSOR + bytes([4])
        doc = self.decode(version() + ash(response(0x23, params)) + ash(response(0x23, gone)))
        self.assertEqual(doc["links"], [])

    def test_ezsp_8_and_14_frame_formats(self):
        annce = bytes([5]) + struct.pack("<H", 0x9772) + LAMP + bytes([0x8E])
        doc = self.decode(version(13, 0x7450)
                          + incoming(0x9772, 0x0000, 0x0013, annce, protocol=13))
        self.assertEqual(doc["stack"], "7.4.5.0")
        self.assertEqual(self.node(doc, "0x9772")["ieee"], ieee_text(LAMP))
        doc = self.decode(version(14, 0x8000)
                          + incoming(0x3333, 0x0104, 0x0006, b"\x18\x01\x0b\x00\x00",
                                     lqi=99, rssi=-80, protocol=14, eui=SENSOR))
        node = self.node(doc, "0x3333")
        self.assertEqual((node["ieee"], node["lqi"], node["rssi"]), (ieee_text(SENSOR), 99, -80))

    def test_corrupt_cancelled_and_truncated_frames_are_ignored(self):
        good = incoming(0x1234, 0x0104, 0x0006, b"\x18\x01\x0b\x00\x00")
        bad_crc = bytearray(good)
        bad_crc[-2] ^= 0x01
        cancelled = good[:-1] + b"\x1a"
        substituted = good[:5] + b"\x18" + good[5:]
        doc = self.decode(version() + bytes(bad_crc) + cancelled + substituted
                          + ash(response(0x45, b"\x00\x01")) + bytes(range(256)) * 4)
        self.assertNotIn("0x1234", [n["nwk"] for n in doc["nodes"]])
        doc = self.decode(version() + bytes(bad_crc) + good)
        self.node(doc, "0x1234")

    def test_node_table_is_bounded(self):
        stream = version()
        for nwk in range(1, 400):
            stream += incoming(nwk, 0x0104, 0x0006, b"\x18\x01\x0b\x00\x00")
        doc = self.decode(stream)
        self.assertEqual(len(doc["nodes"]), 128)
        self.assertEqual(doc["nodes"][0]["type"], "coordinator")

    def test_bridge_relays_unchanged_and_writes_the_map(self):
        master, slave = os.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        mapfile = Path(self.tmp.name) / "zigbee-map.json"
        env = dict(os.environ, LIDAR_EFR32_UART=os.ttyname(slave), LIDAR_EFR32_MAP=str(mapfile))
        # An adb shell starts the bridge with umask 0; the map must still be 0644.
        proc = subprocess.Popen([str(self.binary), "bridge", str(port)], env=env,
                                preexec_fn=lambda: os.umask(0))
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        for _ in range(100):
            try:
                client = socket.create_connection(("127.0.0.1", port), timeout=3)
                break
            except OSError:
                time.sleep(0.05)
        else:
            self.fail("bridge did not listen")
        self.addCleanup(client.close)
        annce = bytes([5]) + struct.pack("<H", 0x9772) + LAMP + bytes([0x8E])
        stream = version() + incoming(0x9772, 0x0000, 0x0013, annce) + b"\x11noise\x7e"
        time.sleep(0.2)
        os.write(master, stream)
        relayed = b""
        deadline = time.time() + 5
        while len(relayed) < len(stream) and time.time() < deadline:
            if select.select([client], [], [], 0.1)[0]:
                relayed += client.recv(4096)
        self.assertEqual(relayed, stream)
        deadline = time.time() + 6
        doc = {}
        while time.time() < deadline:
            if mapfile.exists():
                doc = json.loads(mapfile.read_text())
                if any(n["nwk"] == "0x9772" for n in doc["nodes"]):
                    break
            time.sleep(0.2)
        self.assertEqual(self.node(doc, "0x9772")["ieee"], ieee_text(LAMP))
        self.assertEqual(stat.S_IMODE(mapfile.stat().st_mode), 0o644)
        self.assertFalse(Path(str(mapfile) + ".tmp").exists())
        self.assertIsNone(proc.poll())

    def test_empty_map_path_disables_the_map(self):
        master, slave = os.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        env = dict(os.environ, LIDAR_EFR32_UART=os.ttyname(slave), LIDAR_EFR32_MAP="")
        before = set(Path(self.tmp.name).iterdir())
        proc = subprocess.Popen([str(self.binary), "bridge", str(port)], env=env,
                                cwd=self.tmp.name)
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        time.sleep(0.5)
        os.write(master, version())
        time.sleep(2.5)
        self.assertIsNone(proc.poll())
        self.assertEqual(set(Path(self.tmp.name).iterdir()), before)


if __name__ == "__main__":
    unittest.main()
