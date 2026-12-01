"""params.py (폰 판정 기본값 · PHONE_CLASSES) 테스트.

실행: cd Edge_System && python -m unittest tests/test_params.py
"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import params  # noqa: E402


def env(**kw):
    keys = ('PHONE_CLASSES', 'PHONE_SEC', 'PHONE_END_SEC', 'PHONE_GAP_SEC')
    base = {k: v for k, v in os.environ.items() if k not in keys}
    base.update(kw)
    return mock.patch.dict(os.environ, base, clear=True)


class ParamsTest(unittest.TestCase):
    def test_defaults(self):
        with env():
            self.assertEqual(params.phone_classes(), ('cell phone', 'remote'))
            self.assertEqual((params.phone_sec(), params.phone_end_sec(), params.phone_gap_sec()), (5.0, 3.0, 1.0))

    def test_env_override(self):
        with env(PHONE_CLASSES=' cell phone ,  ', PHONE_SEC='7', PHONE_END_SEC='2.5'):
            self.assertEqual(params.phone_classes(), ('cell phone',))
            self.assertEqual((params.phone_sec(), params.phone_end_sec()), (7.0, 2.5))
        with env(PHONE_CLASSES='', PHONE_SEC='abc'):
            self.assertEqual(params.phone_classes(), ('cell phone', 'remote'))  # 비면 기본값
            self.assertEqual(params.phone_sec(), 5.0)                             # 잘못된 값이면 기본값

    def test_is_phone_counts_remote(self):
        with env():
            self.assertTrue(params.is_phone(['person', 'remote']))     # T3: 폰을 remote 로 분류
            self.assertTrue(params.is_phone(['cell phone']))
            self.assertFalse(params.is_phone(['person', 'book']))
        with env(PHONE_CLASSES='cell phone'):
            self.assertFalse(params.is_phone(['remote']))              # 예전 동작으로 되돌리기
        self.assertTrue(params.is_phone(['mouse'], classes=('mouse',)))


if __name__ == '__main__':
    unittest.main()
