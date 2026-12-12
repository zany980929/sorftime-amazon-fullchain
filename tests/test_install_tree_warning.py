from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class InstallTreeWarningTests(unittest.TestCase):
    def test_tree_hash_drift_only_is_warning_and_installer_exits_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            package = Path(tmp) / 'package'
            shutil.copytree(
                ROOT, package,
                ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '.DS_Store', '.venv'),
            )
            rebuild = subprocess.run([sys.executable, str(package / 'build_manifest.py')], cwd=str(package), capture_output=True, text=True)
            self.assertEqual(rebuild.returncode, 0, (rebuild.stdout + '\n' + rebuild.stderr)[-2000:])
            manifest_path = package / 'manifest.json'
            manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
            skill = next(iter(manifest['skills']))
            manifest['skills'][skill]['tree_sha256'] = '0' * 64
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            import hashlib
            checksums = package / 'CHECKSUMS.sha256'
            lines = []
            for line in checksums.read_text(encoding='utf-8').splitlines():
                if line.endswith('\tmanifest.json'):
                    lines.append(hashlib.sha256(manifest_path.read_bytes()).hexdigest() + '\tmanifest.json')
                else:
                    lines.append(line)
            checksums.write_text('\n'.join(lines) + '\n', encoding='utf-8')
            proc = subprocess.run(
                [sys.executable, str(package / 'install.py'), '--root', str(package), '--verify-only'],
                cwd=str(package), capture_output=True, text=True,
            )
            output = proc.stdout + '\n' + proc.stderr
            self.assertEqual(proc.returncode, 0, output[-2000:])
            self.assertIn('non-fatal package integrity drift', output)
            self.assertIn('manifest_tree_hash_mismatch', output)


if __name__ == '__main__':
    unittest.main()
