'''
Function:
    Tests for output-directory resolution, download location handling and MusicClient integration logic
Author:
    tunefetch contributors
License:
    PolyForm-Noncommercial-1.0.0 (inherited from musicdl)
'''
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from musicdl.modules import SongInfo, IOUtils
from musicdl.musicdl import MusicClient, DEFAULT_OUTPUT_DIR


'''helpers'''
def makesong(song_name='晴天', singers='周杰伦', ext='mp3', file_size_bytes=9_600_000, duration_s=240, source='NeteaseMusicClient', identifier='n1'):
    return SongInfo(source=source, song_name=song_name, singers=singers, ext=ext, file_size_bytes=file_size_bytes, duration_s=duration_s, identifier=identifier)


'''TestResolveOutputDir'''
class TestResolveOutputDir(unittest.TestCase):
    def test_none_defaults_to_tunefetch_outputs(self):
        self.assertEqual(MusicClient.resolveoutputdir(None), DEFAULT_OUTPUT_DIR)
        self.assertEqual(MusicClient.resolveoutputdir('   '), DEFAULT_OUTPUT_DIR)
        self.assertEqual(DEFAULT_OUTPUT_DIR, 'tunefetch_outputs')
    def test_music_resolves_to_system_music_library(self):
        resolved = MusicClient.resolveoutputdir('music')
        self.assertEqual(resolved, str(Path.home() / 'Music'))
        self.assertEqual(MusicClient.resolveoutputdir('MUSIC'), str(Path.home() / 'Music'))
    def test_plain_path_passthrough(self):
        self.assertEqual(MusicClient.resolveoutputdir('D:/music_collection'), 'D:/music_collection')
        self.assertEqual(MusicClient.resolveoutputdir('./downloads'), './downloads')


'''TestIOUtilsOpendir'''
class TestIOUtilsOpendir(unittest.TestCase):
    def test_nonexistent_path_returns_false(self):
        self.assertFalse(IOUtils.opendir(os.path.join(tempfile.gettempdir(), 'tunefetch_not_exists_9x8y7z')))
    def test_empty_path_returns_false(self):
        self.assertFalse(IOUtils.opendir(''))
        self.assertFalse(IOUtils.opendir(None))
    def test_existing_dir_invokes_os_mechanism(self):
        tmpdir = tempfile.mkdtemp()
        if os.name == 'nt':
            with patch('os.startfile') as mocked:
                self.assertTrue(IOUtils.opendir(tmpdir)); mocked.assert_called_once_with(tmpdir)
        else:
            with patch('musicdl.modules.utils.misc.subprocess.run') as mocked:
                self.assertTrue(IOUtils.opendir(tmpdir)); self.assertEqual(mocked.call_count, 1)


'''TestMusicClientOutputIntegration'''
class TestMusicClientOutputIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.mkdtemp()
        cls.client = MusicClient(music_sources=['NeteaseMusicClient'], output_dir=cls.tmpdir, quality='lossless', no_open=True)
    def test_output_dir_routed_to_all_clients(self):
        self.assertEqual(self.client.output_dir, os.path.abspath(self.tmpdir))
        for work_dir in self.client.work_dirs.values(): self.assertEqual(work_dir, os.path.abspath(self.tmpdir))
    def test_cart_file_under_output_dir(self):
        self.assertEqual(os.path.dirname(self.client.cart.cart_file), os.path.abspath(self.tmpdir))
    def test_invalid_quality_rejected(self):
        with self.assertRaises(AssertionError): MusicClient(music_sources=['NeteaseMusicClient'], quality='flac8k')
    def test_default_quality_is_best(self):
        client = MusicClient(music_sources=['NeteaseMusicClient'])
        self.assertEqual(client.quality_policy, 'best')
    def test_setqualitypolicy(self):
        self.client.setqualitypolicy('high320')
        self.assertEqual(self.client.quality_policy, 'high320')
        self.client.setqualitypolicy('nope')
        self.assertEqual(self.client.quality_policy, 'high320')
        self.client.setqualitypolicy('best')
    def test_setoutputdir_migrates_workdirs_and_cart(self):
        new_dir = os.path.join(tempfile.mkdtemp(), 'nested', 'target')
        with patch('builtins.input', return_value='n'):
            self.client.setoutputdir(new_dir)
        self.assertEqual(self.client.output_dir, os.path.abspath(new_dir))
        for work_dir in self.client.work_dirs.values(): self.assertEqual(work_dir, os.path.abspath(new_dir))
        self.assertTrue(os.path.isdir(new_dir))
        self.assertEqual(os.path.dirname(self.client.cart.cart_file), os.path.abspath(new_dir))
        # cart migration kept existing items
        self.client.cart.add([makesong(identifier='m')])
        self.client.setoutputdir(self.tmpdir)
        self.assertEqual(len(self.client.cart), 1)
        self.client.cart.clear()


'''TestQualityPolicyIntegration'''
class TestQualityPolicyIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = MusicClient(music_sources=['NeteaseMusicClient'], quality='best', no_open=True)
    def setUp(self):
        self.client.quality_policy = 'best'
    def test_filtersearchresults_best_passthrough(self):
        items = [makesong(), SongInfo(source='NeteaseMusicClient', song_name='ep', episodes=[makesong()])]
        search_results = {'NeteaseMusicClient': items}
        self.assertEqual(self.client.filtersearchresults(search_results), search_results)
    def test_filtersearchresults_lossless_keeps_episodes_parent(self):
        flac = makesong(ext='flac', file_size_bytes=26_000_000)
        mp3 = makesong(ext='mp3', file_size_bytes=3_840_000)
        episodes_parent = SongInfo(source='XimalayaMusicClient', song_name='ep', episodes=[makesong()])
        self.client.quality_policy = 'lossless'
        filtered = self.client.filtersearchresults({'NeteaseMusicClient': [flac, mp3, episodes_parent]})
        self.assertEqual(filtered['NeteaseMusicClient'], [flac, episodes_parent])
    def test_filtersearchresults_high320(self):
        flac = makesong(ext='flac', file_size_bytes=26_000_000)
        mp3_320 = makesong(ext='mp3', file_size_bytes=9_600_000)
        mp3_128 = makesong(ext='mp3', file_size_bytes=3_840_000)
        self.client.quality_policy = 'high320'
        filtered = self.client.filtersearchresults({'NeteaseMusicClient': [flac, mp3_320, mp3_128]})
        self.assertEqual(filtered['NeteaseMusicClient'], [flac, mp3_320])
    def test_replaceswithbest_upgrades_across_sources(self):
        mp3_320 = makesong(ext='mp3', file_size_bytes=9_600_000, source='NeteaseMusicClient', identifier='n1')
        flac = makesong(ext='flac', file_size_bytes=26_000_000, source='QobuzMusicClient', identifier='q1')
        search_results = {'NeteaseMusicClient': [mp3_320], 'QobuzMusicClient': [flac]}
        replaced = self.client.replaceswithbest(selected_song_infos=[mp3_320], search_results=search_results)
        self.assertEqual(replaced, [flac])
    def test_replaceswithbest_keeps_selected_when_already_best(self):
        flac = makesong(ext='flac', file_size_bytes=26_000_000, source='QobuzMusicClient', identifier='q1')
        mp3_320 = makesong(ext='mp3', file_size_bytes=9_600_000, source='NeteaseMusicClient', identifier='n1')
        search_results = {'NeteaseMusicClient': [mp3_320], 'QobuzMusicClient': [flac]}
        self.assertEqual(self.client.replaceswithbest([flac], search_results), [flac])
    def test_replaceswithbest_disabled_for_other_policies(self):
        mp3_320 = makesong(ext='mp3', file_size_bytes=9_600_000, source='NeteaseMusicClient', identifier='n1')
        flac = makesong(ext='flac', file_size_bytes=26_000_000, source='QobuzMusicClient', identifier='q1')
        search_results = {'NeteaseMusicClient': [mp3_320], 'QobuzMusicClient': [flac]}
        self.client.quality_policy = 'lossless'
        self.assertEqual(self.client.replaceswithbest([mp3_320], search_results), [mp3_320])
        self.client.quality_policy = 'best'
    def test_replaceswithbest_fake_lossless_not_used(self):
        fake = makesong(ext='flac', file_size_bytes=6_000_000, source='KuwoMusicClient', identifier='k1')
        mp3_320 = makesong(ext='mp3', file_size_bytes=9_600_000, source='NeteaseMusicClient', identifier='n1')
        search_results = {'NeteaseMusicClient': [mp3_320], 'KuwoMusicClient': [fake]}
        self.assertEqual(self.client.replaceswithbest([mp3_320], search_results), [mp3_320])
    def test_replaceswithbest_no_identity_match_keeps_original(self):
        lonely = makesong(song_name='different', source='NeteaseMusicClient', identifier='n2')
        self.assertEqual(self.client.replaceswithbest([lonely], {'NeteaseMusicClient': [lonely]}), [lonely])


'''TestMaybeOpenDir'''
class TestMaybeOpenDir(unittest.TestCase):
    def makeclient(self, no_open):
        return MusicClient(music_sources=['NeteaseMusicClient'], no_open=no_open)
    def test_no_open_is_silent(self):
        client = self.makeclient(no_open=True)
        song = makesong()
        song._save_path = os.path.join(tempfile.gettempdir(), 'a.mp3')
        with patch('builtins.input', side_effect=AssertionError('input should not be called')) as mocked_input, patch.object(IOUtils, 'opendir') as mocked_opendir:
            client.maybeopendir([song])
            mocked_input.assert_not_called(); mocked_opendir.assert_not_called()
    def test_confirm_yes_opens_dir(self):
        client = self.makeclient(no_open=False)
        song = makesong()
        song._save_path = os.path.join(tempfile.gettempdir(), 'a.mp3')
        with patch('builtins.input', return_value='y'), patch.object(IOUtils, 'opendir') as mocked_opendir:
            client.maybeopendir([song])
            self.assertEqual(mocked_opendir.call_count, 1)
    def test_decline_does_not_open(self):
        client = self.makeclient(no_open=False)
        song = makesong()
        song._save_path = os.path.join(tempfile.gettempdir(), 'a.mp3')
        with patch('builtins.input', return_value='n'), patch.object(IOUtils, 'opendir') as mocked_opendir:
            client.maybeopendir([song])
            mocked_opendir.assert_not_called()
    def test_empty_download_list_is_silent(self):
        client = self.makeclient(no_open=False)
        with patch('builtins.input', side_effect=AssertionError('input should not be called')):
            client.maybeopendir([])


'''TestCartIntegration'''
class TestCartIntegration(unittest.TestCase):
    def test_searchandselect_adds_to_cart(self):
        tmpdir = tempfile.mkdtemp()
        client = MusicClient(music_sources=['NeteaseMusicClient'], output_dir=tmpdir, no_open=True)
        client.quality_policy = 'best'
        songs = [makesong(identifier='n1'), makesong(identifier='n2', song_name='夜曲')]
        client.search = lambda keyword: {'NeteaseMusicClient': songs}
        client.printandselectsearchresults = lambda search_results: songs
        with patch('builtins.input', return_value='c'):
            client.searchandselect('test')
        self.assertEqual(len(client.cart), 2)
        client.cart.clear()
    def test_cart_survives_new_client_instance(self):
        tmpdir = tempfile.mkdtemp()
        client1 = MusicClient(music_sources=['NeteaseMusicClient'], output_dir=tmpdir)
        client1.cart.add([makesong(identifier='persist')])
        client2 = MusicClient(music_sources=['NeteaseMusicClient'], output_dir=tmpdir)
        self.assertEqual(len(client2.cart), 1)
        self.assertEqual(client2.cart.items[0].identifier, 'persist')
        client2.cart.clear()


def tearDownModule():
    '''clean up the default output dir created by MusicClient constructions in the repo root'''
    import shutil
    default_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), DEFAULT_OUTPUT_DIR)
    shutil.rmtree(default_dir, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
