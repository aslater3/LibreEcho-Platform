"""Read only migration markers and mux wiring. No network databases or radio IO."""
import argparse
import json
from pathlib import Path
import stat

MARKERS = ('/property/persist.zigbee.stack_mig_state',
           '/misc/dsr/zboss/stack_mig_state',
           '/property/persist.zigbee.conn_db_migrate',
           '/misc/dsr/zboss/conn_db_migrate',
           '/property/persist.zigbee.sh_migrate')
MUX = '/system/etc/init/init.zb_mux.rc'


def classify(markers, scripts):
    result = dict(stock_profile='unknown', live_protocol='unverified',
                  direct_ezsp_allowed=False)
    if len(markers) != len(MARKERS) or any(m != b'success' for m in markers):
        return result
    if len(scripts) != 2:
        return result
    for script in scripts:
        if not script:
            return result
        lines = script.replace(b'\\\n', b' ').splitlines()
        services = [line.split() for line in lines if line.split()[:2] == [b'service', b'zb_mux']]
        if len(services) != 1:
            return result
        tokens = services[0]
        if tokens[2:3] != [b'/system/bin/zb_mux'] or len(tokens[3:]) % 2:
            return result
        pairs = list(zip(tokens[3::2], tokens[4::2]))
        if [v for k, v in pairs if k == b'-i'] != [b'/dev/ttyMT2']:
            return result
        if sorted(v for k, v in pairs if k == b'-o') != [b'0:/data/misc/dsr/ttyOpenThread', b'2:/data/misc/dsr/ttyZigbee']:
            return result
    result['stock_profile'] = 'migrated_dsr_mux_uart2_thread0_zigbee2'
    return result


def bounded(fs, path, limit):
    try:
        node = fs.get(path)
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(node.filetype) or not 0 < node.size <= limit:
        return None
    data = node.open().read(limit + 1)
    return data if len(data) == node.size else None


def inspect_backup(folder):
    from dissect.extfs import ExtFS
    from dissect.util.stream import RangeStream
    parts = json.loads((folder / 'partitions.json').read_text())
    with (folder / 'mmcblk0.img').open('rb') as disk:
        size = disk.seek(0, 2)
        def partition(name):
            p, = [item for item in parts if item['name'] == name]
            start, length = p['offset'], p['bytes']
            if not (0 < start < start + length <= size):
                raise ValueError('invalid partition bounds')
            return ExtFS(RangeStream(disk, start, length))
        user = partition('userdata')
        return classify([bounded(user, path, 7) for path in MARKERS],
                        [bounded(partition(name), MUX, 16384) for name in ('system_a', 'system_b')])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('backup', type=Path)
    print(json.dumps(inspect_backup(parser.parse_args().backup), sort_keys=True))
