'''
Function:
    Tests for cookies related utils (musicdl.modules.utils.cookies)
Author:
    tunefetch contributors
License:
    PolyForm-Noncommercial-1.0.0 (inherited from musicdl)
'''
import os
import pickle
import shutil
import tempfile
import unittest
from musicdl.modules import cookies2dict, cookies2string, cachecookies


'''TestCookies2Dict'''
class TestCookies2Dict(unittest.TestCase):
    def test_dict_passthrough(self):
        self.assertEqual(cookies2dict({'a': '1'}), {'a': '1'})
    def test_string_parsed(self):
        self.assertEqual(cookies2dict('a=1; b=2'), {'a': '1', 'b': '2'})
    def test_none_and_empty(self):
        self.assertEqual(cookies2dict(None), {})
        self.assertEqual(cookies2dict(''), {})
    def test_invalid_type_raises(self):
        with self.assertRaises(TypeError): cookies2dict(123)


'''TestCookies2String'''
class TestCookies2String(unittest.TestCase):
    def test_string_passthrough(self):
        self.assertEqual(cookies2string('a=1'), 'a=1')
    def test_dict_serialized(self):
        out = cookies2string({'a': '1', 'b': 2})
        self.assertIn('a=1', out)
        self.assertIn('b=2', out)
    def test_none_returns_empty(self):
        self.assertEqual(cookies2string(None), '')
        self.assertEqual(cookies2string(''), '')
    def test_invalid_type_raises(self):
        with self.assertRaises(TypeError): cookies2string(3.14)


'''TestCachecookies'''
class TestCachecookies(unittest.TestCase):
    def setUp(self): self.tmpdir = tempfile.mkdtemp()
    def tearDown(self): shutil.rmtree(self.tmpdir, ignore_errors=True)
    def test_roundtrip_and_merge_across_clients(self):
        cache_path = os.path.join(self.tmpdir, 'cookies.pkl')
        cachecookies('ClientA', cache_path, {'a': '1'})
        cachecookies('ClientB', cache_path, {'b': '2'})
        with open(cache_path, 'rb') as fp: data = pickle.load(fp)
        self.assertEqual(data, {'ClientA': {'a': '1'}, 'ClientB': {'b': '2'}})
    def test_rerun_overwrites_same_client(self):
        cache_path = os.path.join(self.tmpdir, 'cookies.pkl')
        cachecookies('ClientA', cache_path, {'a': '1'})
        cachecookies('ClientA', cache_path, {'a': '2'})
        with open(cache_path, 'rb') as fp: data = pickle.load(fp)
        self.assertEqual(data, {'ClientA': {'a': '2'}})


if __name__ == '__main__':
    unittest.main()
