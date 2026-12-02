'''
Function:
    Tests for optional import utils (musicdl.modules.utils.importutils)
Author:
    tunefetch contributors
License:
    PolyForm-Noncommercial-1.0.0 (inherited from musicdl)
'''
import os
import sys
import json
import types
import unittest
import warnings
from musicdl.modules.utils.importutils import optionalimport, optionalimportfrom


'''TestOptionalImport'''
class TestOptionalImport(unittest.TestCase):
    def setUp(self):
        self._missing_backup = getattr(optionalimport, '_missing', None)
        optionalimport._missing = set()
    def tearDown(self):
        if self._missing_backup is not None: optionalimport._missing = self._missing_backup
        else:
            if hasattr(optionalimport, '_missing'): del optionalimport._missing
    def test_returns_stdlib_module(self):
        self.assertIs(optionalimport('os'), os)
        self.assertIs(optionalimport('json'), json)
    def test_missing_module_returns_none_and_recorded(self):
        name = 'definitely_missing_module_for_tunefetch_test'
        self.assertIsNone(optionalimport(name))
        self.assertIn(name, getattr(optionalimport, '_missing'))
    def test_warning_only_first_time(self):
        name = 'another_missing_module_tunefetch_xyz'
        with self.assertWarns(ImportWarning):
            self.assertIsNone(optionalimport(name, show_warning=True))
        with self.subTest('second call silent'):
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter('always')
                self.assertIsNone(optionalimport(name, show_warning=True))
            self.assertEqual(len([w for w in caught if issubclass(w.category, ImportWarning)]), 0)
    def test_no_warning_by_default(self):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            self.assertIsNone(optionalimport('yet_another_missing_tunefetch_module'))
        self.assertEqual(len(caught), 0)
    def test_sysmodules_fast_path(self):
        fake = types.ModuleType('fake_tunefetch_module')
        sys.modules['fake_tunefetch_module'] = fake
        try:
            self.assertIs(optionalimport('fake_tunefetch_module'), fake)
        finally:
            del sys.modules['fake_tunefetch_module']


'''TestOptionalImportFrom'''
class TestOptionalImportFrom(unittest.TestCase):
    def setUp(self):
        self._missing_backup = getattr(optionalimportfrom, '_missing', None)
        optionalimportfrom._missing = set()
    def tearDown(self):
        if self._missing_backup is not None: optionalimportfrom._missing = self._missing_backup
        else:
            if hasattr(optionalimportfrom, '_missing'): del optionalimportfrom._missing
    def test_import_attr_from_module(self):
        self.assertIs(optionalimportfrom('os', 'path'), os.path)
        self.assertIs(optionalimportfrom('json', 'dumps'), json.dumps)
    def test_missing_attr_falls_back_to_submodule_import_and_returns_none(self):
        self.assertIsNone(optionalimportfrom('os', 'definitely_missing_attr_tunefetch'))
        self.assertIn(('os', 'definitely_missing_attr_tunefetch'), getattr(optionalimportfrom, '_missing'))
    def test_missing_module_returns_none(self):
        self.assertIsNone(optionalimportfrom('no_such_module_tunefetch', 'attr'))
        self.assertIn(('no_such_module_tunefetch', 'attr'), getattr(optionalimportfrom, '_missing'))
    def test_warning_only_first_time(self):
        key = ('ghost_module_tunefetch', 'ghost_attr')
        with self.assertWarns(ImportWarning):
            self.assertIsNone(optionalimportfrom(*key, show_warning=True))
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            self.assertIsNone(optionalimportfrom(*key, show_warning=True))
        self.assertEqual(len([w for w in caught if issubclass(w.category, ImportWarning)]), 0)
    def test_sysmodules_fast_path_attr(self):
        fake = types.ModuleType('fake_tunefetch_mod2')
        fake.marker = 'OK'
        sys.modules['fake_tunefetch_mod2'] = fake
        try:
            self.assertEqual(optionalimportfrom('fake_tunefetch_mod2', 'marker'), 'OK')
        finally:
            del sys.modules['fake_tunefetch_mod2']


if __name__ == '__main__':
    unittest.main()
