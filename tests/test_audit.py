import importlib.util
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from uy_rut_validation_claim_audit.audit import audit, claims, evidence, prose
from uy_rut_validation_claim_audit.phrases import RUTVALIDATION, NORUTVALIDATION, GENERIC_NAMES


class AuditTests(unittest.TestCase):
    def test_phrases(self):
        for items, count in ((RUTVALIDATION, 50), (NORUTVALIDATION, 24), (GENERIC_NAMES, 24)):
            self.assertEqual(len(items), count)
            self.assertEqual(len(set(items)), count)
        for phrase in NORUTVALIDATION:
            self.assertTrue(any(p in phrase for p in RUTVALIDATION), phrase)
            self.assertEqual(claims(phrase), (False, True))
        for phrase in RUTVALIDATION:
            self.assertEqual(claims(phrase), (True, False), phrase)
        self.assertEqual(claims('Does not validate rut; verify rut number.'), (True, True))
        self.assertEqual(claims(prose('```\nvalidate rut\n```')), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.uy.rut\nstdnum.uy.rut.validate(x)', 'from stdnum.uy import rut as card\ncard.is_valid(x)', 'from stdnum.uy.rut import validate as check\ncheck(x)', 'from custom import is_valid_rut\nis_valid_rut(x)', 'obj.check_uruguay_tax_number(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.uy.rut import validate\nvalidate = other\nvalidate(x)', 'from stdnum.uy import rut\ncard = other\ncard.validate(x)', 'def validate(x): pass\nvalidate(x)', 'broken !'):
            self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate rut.\n')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.uy.rut import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'uy_rut_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-uy-rut-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'app.py').write_text('from stdnum.uy.rut import is_valid\nis_valid(x)\n')
            (root / 'README.md').write_text('It does not validate rut.\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-uy-rut-validation-claim-false')
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(run(str(root / 'missing')).returncode, 1)

    def test_self_audit_and_text(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))

    def test_version(self):
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
        result = subprocess.run([sys.executable, '-m', 'uy_rut_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_rut(self):
        from stdnum.uy import rut
        from stdnum.exceptions import InvalidFormat, InvalidLength, InvalidChecksum, InvalidComponent
        for name in ('validate', 'is_valid', 'compact', 'clean', 'format', 'calc_check_digit'):
            self.assertTrue(callable(getattr(rut, name)), name)
        for name in ('split', 'mask', 'info', 'checksum', 'calc_check_digits', 'get_type', 'get_birth_date'):
            self.assertFalse(hasattr(rut, name), name)
        for value in ('211003420017', '211406340011', '011003420014', '221003420014'):
            self.assertEqual(rut.validate(value), value)
            self.assertTrue(rut.is_valid(value))
        self.assertEqual(rut.validate('21-100342-001-7'), '211003420017')
        self.assertEqual(rut.validate('UY 21 140634 001 1'), '211406340011')
        self.assertEqual(rut.validate('uy211406340011'), '211406340011')
        cases = ((InvalidLength, ('', '12345678', '21100342001', '2110034200177', '21.100342.001.7')),
                 (InvalidFormat, ('21100342001A',)),
                 (InvalidComponent, ('001003420017', '231003420017', '210000000017', '211003420027', '000000000000')),
                 (InvalidChecksum, ('210303670014', '211003420018')))
        for exception, values in cases:
            for value in values:
                with self.subTest(value=value), self.assertRaises(exception):
                    rut.validate(value)
                self.assertFalse(rut.is_valid(value))
        self.assertEqual(rut.calc_check_digit('211003420017'), '7')
        self.assertEqual(rut.calc_check_digit(''), '0')
        self.assertEqual(rut.calc_check_digit('21100006001'), '10')
        self.assertEqual(rut.format('211003420017'), '21-100342-001-7')
        self.assertEqual(rut.format('123456789012'), '12-345678-901-2')
        with self.assertRaises(IndexError):
            rut.format('')
        self.assertEqual(rut.compact('UY 21-100342-001-7'), '211003420017')
        self.assertEqual(rut.validate('  211003420017  '), '211003420017')
        self.assertEqual(rut.validate('\uff12\uff11\uff11\uff10\uff10\uff13\uff14\uff12\uff10\uff10\uff11\uff17'), '211003420017')

if __name__ == '__main__':
    unittest.main()
