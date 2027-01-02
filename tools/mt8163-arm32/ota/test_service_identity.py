"""Real kernel proc executable links and shipped strict identity helpers."""
import hashlib
import os
from pathlib import Path
import shlex
import shutil
import socket
import subprocess
import tempfile
import unittest

SOURCE = Path(__file__).resolve().parents[1] / 'initramfs/libreecho-generation-transaction'

class ServiceIdentity(unittest.TestCase):
    def probe(self, engine=True, corrupt=False, controller_bad=False, wrong_path=False, feature='airplay2'):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            run, var = root / 'run', root / 'var'
            var.mkdir(); (run / 'libreecho').mkdir(parents=True)
            controller = root / 'libreecho-airplayd'
            shutil.copyfile('/bin/busybox', controller); controller.chmod(0o755)
            name = 'libreecho-audio-engine' if feature == 'airplay2' else 'libreecho-ttsd'
            binary = run / f'libreecho/features/{feature}/root/usr/local/sbin/{name}'
            binary.parent.mkdir(parents=True)
            shutil.copyfile('/bin/busybox', binary); binary.chmod(0o755)
            expected = hashlib.sha256(binary.read_bytes()).hexdigest()
            processes = []
            def child(path):
                p = subprocess.Popen(['busybox', 'sleep', '60'], executable=str(path))
                processes.append(p)
                return p
            try:
                path = controller if feature == 'airplay2' else binary
                if controller_bad or wrong_path:
                    path = root / 'unrelated'
                    shutil.copyfile('/bin/busybox', path); path.chmod(0o755)
                owner = child(path)
                if feature == 'airplay2' and engine:
                    engine_path = binary
                    if wrong_path:
                        engine_path = root / 'unrelated-engine'
                        shutil.copyfile('/bin/busybox', engine_path); engine_path.chmod(0o755)
                    child(engine_path)
                service = 'airplayd' if feature == 'airplay2' else 'ttsd'
                (var / f'libreecho-{service}.pid').write_text(f'{owner.pid}\n')
                if corrupt: expected = '0' * 64
                manifest = root / 'manifest'
                manifest.write_text(f'feature_{feature}_daemon_sha256={expected}\nfeature_{feature}_daemon_path=usr/local/sbin/{name}\n')
                sockpath = run / 'libreecho' / ('airplay.sock' if feature == 'airplay2' else 'tts.sock')
                with socket.socket(socket.AF_UNIX) as sock:
                    sock.bind(str(sockpath))
                    text = SOURCE.read_text().split('# Observation commands')[0]
                    text = text.replace('/usr/local/sbin/libreecho-airplayd', str(controller))
                    for key, val in dict(PROC_ROOT='/proc', RUN_ROOT=run, VAR_RUN_ROOT=var, PROC_NET_UNIX='/proc/net/unix', MANIFEST=manifest).items():
                        text += f'\n{key}={shlex.quote(str(val))}\n'
                    return subprocess.run(['/bin/busybox', 'sh'], input=text + f'\nservice_probe {feature}\n', text=True, capture_output=True)
            finally:
                for p in processes: p.terminate(); p.wait()

    def test_distinct_controller_and_signed_engine_pass(self):
        r = self.probe(); self.assertEqual(r.returncode, 0, r.stderr)
    def test_missing_engine_rejected(self):
        self.assertNotEqual(self.probe(engine=False).returncode, 0)
    def test_changed_engine_rejected(self):
        self.assertNotEqual(self.probe(corrupt=True).returncode, 0)
    def test_changed_controller_rejected(self):
        self.assertNotEqual(self.probe(controller_bad=True).returncode, 0)
    def test_matching_bytes_outside_candidate_mount_rejected(self):
        self.assertNotEqual(self.probe(wrong_path=True).returncode, 0)
    def test_other_services_still_require_signed_daemon(self):
        r = self.probe(feature='tts'); self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotEqual(self.probe(feature='tts', wrong_path=True).returncode, 0)
        self.assertNotEqual(self.probe(feature='tts', corrupt=True).returncode, 0)

class VoiceTopologyIdentity(unittest.TestCase):
    """Exercise the real required-service gate with proc handles and Unix sockets."""

    def probe(self, mode='custom', integrations=0, defect=None, feature='stt',
              running_mode=None, config_missing=False):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            run, var, boot = root / 'r', root / 'v', root / 'boot'
            var.mkdir(); boot.mkdir(); (run / 'libreecho').mkdir(parents=True)
            config = root / 'config'
            if not config_missing:
                config.write_text('{"voice_pipeline_mode":"%s","integrations":%d}' %
                                  (mode, integrations))
            manifest = root / 'manifest'
            lines = ['service_profile=production']
            processes, sockets = [], []
            running_mode = mode if running_mode is None else running_mode
            try:
                for item, service, sockname in (('tts', 'ttsd', 'tts'),
                                                ('wakeword', 'waked', 'wakeword'),
                                                ('stt', 'sttd', 'stt'),
                                                ('assistant', 'agentd', 'agent')):
                    name = f'libreecho-{service}'
                    local = run / f'libreecho/features/{item}/root/usr/local/sbin/{name}'
                    local.parent.mkdir(parents=True)
                    shutil.copyfile('/bin/busybox', local); local.chmod(0o755)
                    digest = hashlib.sha256(local.read_bytes()).hexdigest()
                    lines += [f'feature_{item}_daemon_path=usr/local/sbin/{name}',
                              f'feature_{item}_daemon_sha256={digest}']
                    path = local
                    if item in ('stt', 'tts') and running_mode == 'custom':
                        path = boot / (name + '-wyoming')
                        shutil.copyfile('/bin/busybox', path); path.chmod(0o755)
                    expected_path = path
                    if item == feature and defect == 'wrong-path':
                        path = root / 'unrelated'
                        shutil.copyfile(expected_path, path); path.chmod(0o755)
                    process = subprocess.Popen(['busybox', 'sleep', '60'], executable=str(path))
                    processes.append(process)
                    pidfile = var / f'libreecho-{service}.pid'
                    pidfile.write_text(f'{process.pid}\n')
                    sockpath = run / f'libreecho/{sockname}.sock'
                    sock = socket.socket(socket.AF_UNIX)
                    sockets.append(sock)
                    sock.bind(str(sockpath))
                    if item == feature:
                        if defect == 'missing-pid': pidfile.unlink()
                        if defect == 'invalid-pid': pidfile.write_text('not-a-pid\n')
                        if defect == 'dead-pid':
                            process.terminate(); process.wait()
                        if defect == 'missing-socket': sockpath.unlink()
                        if defect == 'regular-socket':
                            sockpath.unlink(); sockpath.touch()
                        if defect == 'exe-hash':
                            # Keep the original executable open in the process,
                            # but replace the expected pathname with other bytes.
                            expected_path.rename(root / 'old-exe')
                            expected_path.write_bytes(b'changed')
                            expected_path.chmod(0o755)
                        if defect == 'missing-controller': expected_path.unlink()
                        if defect == 'nonexecutable-controller': expected_path.chmod(0o644)
                        if defect == 'symlink':
                            expected_path.rename(root / 'old-exe')
                            expected_path.symlink_to(root / 'old-exe')
                manifest.write_text('\n'.join(lines) + '\n')
                text = SOURCE.read_text().split('# Observation commands')[0]
                # Redirect only the fixed boot binary prefix, not identity logic.
                text = text.replace('controller=/usr/local/sbin/', f'controller={boot}/')
                proc_net = '/proc/net/unix'
                if defect == 'unregistered-socket':
                    proc_net = root / 'unix'
                    proc_net.write_text('')
                for key, val in dict(PROC_ROOT='/proc', RUN_ROOT=run, VAR_RUN_ROOT=var,
                                     PROC_NET_UNIX=proc_net, MANIFEST=manifest,
                                     CONFIG_FILE=config).items():
                    text += f'\n{key}={shlex.quote(str(val))}\n'
                return subprocess.run(['/bin/busybox', 'sh'],
                                      input=text + '\nverify_required_services\n',
                                      text=True, capture_output=True, timeout=10)
            finally:
                for sock in sockets: sock.close()
                for process in processes:
                    if process.poll() is None: process.terminate()
                    process.wait(timeout=5)

    def test_custom_wyoming_topology_passes(self):
        result = self.probe()
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_custom_speech_still_requires_exact_live_executable_and_socket(self):
        for feature in ('stt', 'tts'):
            for defect in ('wrong-path', 'exe-hash', 'symlink', 'missing-pid',
                           'invalid-pid', 'dead-pid', 'missing-socket',
                           'regular-socket', 'unregistered-socket',
                           'missing-controller', 'nonexecutable-controller'):
                with self.subTest(feature=feature, defect=defect):
                    result = self.probe(feature=feature, defect=defect)
                    self.assertNotEqual(result.returncode, 0, result.stderr)
                    self.assertIn('ERROR:', result.stderr)

    def test_custom_does_not_relax_wakeword_or_assistant(self):
        for feature in ('wakeword', 'assistant'):
            with self.subTest(feature=feature):
                self.assertNotEqual(self.probe(feature=feature, defect='wrong-path').returncode, 0)

    def test_local_and_default_modes_keep_signed_speech_identity(self):
        for mode in ('local', '', 'unknown', 'home-assistant'):
            with self.subTest(mode=mode):
                result = self.probe(mode=mode)
                self.assertEqual(result.returncode, 0, result.stderr)
                for feature in ('stt', 'tts'):
                    self.assertNotEqual(self.probe(mode=mode, running_mode='custom',
                                                  feature=feature).returncode, 0)
        result = self.probe(mode='local', config_missing=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotEqual(self.probe(config_missing=True).returncode, 0)

    def test_custom_rejects_local_speech_processes(self):
        self.assertNotEqual(self.probe(running_mode='local').returncode, 0)

    def test_ha_keeps_existing_speech_skip_but_requires_wakeword(self):
        for feature in ('stt', 'tts', 'assistant'):
            result = self.probe(integrations=1, feature=feature, defect='missing-pid')
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotEqual(self.probe(integrations=1, feature='wakeword',
                                      defect='missing-pid').returncode, 0)


if __name__ == '__main__': unittest.main()
