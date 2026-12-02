'''
Function:
    Tests for the client registry (musicdl.modules.utils.modulebuilder / musicdl.modules.sources.MusicClientBuilder)
Author:
    tunefetch contributors
License:
    PolyForm-Noncommercial-1.0.0 (inherited from musicdl)
'''
import shutil
import tempfile
import unittest
import collections
from musicdl.modules import MusicClientBuilder, BuildMusicClient
from musicdl.modules.utils import BaseModuleBuilder


'''ToyModule'''
class ToyModule():
    def __init__(self, **kwargs): self.kwargs = kwargs


'''ToyBuilder'''
class ToyBuilder(BaseModuleBuilder):
    REGISTERED_MODULES = collections.OrderedDict()


'''TestBaseModuleBuilder'''
class TestBaseModuleBuilder(unittest.TestCase):
    def setUp(self): self.builder = ToyBuilder()
    def tearDown(self): self.builder.clear()
    def test_register_and_get(self):
        self.builder.register('ToyModule', ToyModule)
        self.assertIs(self.builder.get('ToyModule'), ToyModule)
        self.assertIn('ToyModule', list(self.builder.keys()))
    def test_register_duplicate_name_rejected(self):
        self.builder.register('ToyModule', ToyModule)
        with self.assertRaises(AssertionError): self.builder.register('ToyModule', ToyModule)
    def test_renew_replaces_existing_module(self):
        self.builder.register('ToyModule', ToyModule)
        self.builder.renew('ToyModule', lambda **kw: None)
        self.assertIsNot(self.builder.get('ToyModule'), ToyModule)
    def test_renew_missing_name_rejected(self):
        with self.assertRaises(AssertionError): self.builder.renew('Nope', ToyModule)
    def test_pop_removes_and_returns(self):
        self.builder.register('ToyModule', ToyModule)
        module = self.builder.pop('ToyModule')
        self.assertIs(module, ToyModule)
        with self.assertRaises(AssertionError): self.builder.pop('ToyModule')
    def test_delete_removes_entry(self):
        self.builder.register('ToyModule', ToyModule)
        self.builder.delete('ToyModule')
        self.assertEqual(list(self.builder.keys()), [])
    def test_build_instantiates_with_remaining_cfg(self):
        self.builder.register('ToyModule', ToyModule)
        module = self.builder.build({'type': 'ToyModule', 'k': 'v'})
        self.assertIsInstance(module, ToyModule)
        self.assertEqual(module.kwargs, {'k': 'v'})
    def test_init_registers_and_renews(self):
        builder = ToyBuilder(requires_register_modules={'ToyModule': ToyModule})
        self.assertIs(builder.get('ToyModule'), ToyModule)
        builder = ToyBuilder(requires_renew_modules={'ToyModule': lambda **kw: None})
        self.assertIsNot(builder.get('ToyModule'), ToyModule)
    def test_items_values_copy_update(self):
        self.builder.register('ToyModule', ToyModule)
        self.assertEqual(len(list(self.builder.items())), 1)
        self.assertEqual(len(list(self.builder.values())), 1)
        self.assertIn('ToyModule', self.builder.copy())
        self.builder.update({'Another': ToyModule})
        self.assertEqual(len(list(self.builder.keys())), 2)
    def test_isolated_registry_between_builder_classes(self):
        self.builder.register('ToyModule', ToyModule)
        self.assertNotIn('ToyModule', MusicClientBuilder.REGISTERED_MODULES)


'''TestMusicClientBuilder'''
class TestMusicClientBuilder(unittest.TestCase):
    def test_major_sources_registered(self):
        for name in ('NeteaseMusicClient', 'QQMusicClient', 'KugouMusicClient', 'KuwoMusicClient', 'MiguMusicClient', 'QianqianMusicClient', 'QobuzMusicClient', 'TIDALMusicClient', 'XimalayaMusicClient', 'GequbaoMusicClient', 'BilibiliMusicClient'): self.assertIn(name, MusicClientBuilder.REGISTERED_MODULES)
    def test_registry_size(self):
        self.assertEqual(len(MusicClientBuilder.REGISTERED_MODULES), 57)
    def test_build_returns_concrete_client(self):
        work_dir = tempfile.mkdtemp(prefix='tf_builder_')
        try:
            client = BuildMusicClient({'type': 'NeteaseMusicClient', 'work_dir': work_dir, 'disable_print': True})
            self.assertEqual(client.source, 'NeteaseMusicClient')
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
