'''
Function:
    Tests for the SongInfo data model (musicdl.modules.utils.data)
Author:
    tunefetch contributors
License:
    PolyForm-Noncommercial-1.0.0 (inherited from musicdl)
'''
import os
import shutil
import tempfile
import unittest
from musicdl.modules import SongInfo


'''TestSongInfoBasics'''
class TestSongInfoBasics(unittest.TestCase):
    def test_default_field_values(self):
        song = SongInfo()
        self.assertEqual(song.raw_data, {})
        self.assertIsNone(song.source)
        self.assertIsNone(song.episodes)
        self.assertEqual(song.protocol, 'HTTP')
        self.assertEqual(song.chunk_size, 1024 * 1024)
        self.assertEqual(song.work_dir, './')
    def test_fieldnames_contains_core_fields(self):
        names = SongInfo.fieldnames()
        for key in ('source', 'root_source', 'song_name', 'singers', 'album', 'ext', 'file_size_bytes', 'file_size', 'duration_s', 'duration', 'lyric', 'cover_url', 'episodes', 'download_url', 'download_url_status', 'work_dir', '_save_path', 'identifier'): self.assertIn(key, names)
    def test_getitem_setitem_valid_keys(self):
        song = SongInfo()
        song['song_name'] = '晴天'
        self.assertEqual(song['song_name'], '晴天')
        song['file_size_bytes'] = 1024
        self.assertEqual(song.file_size_bytes, 1024)
    def test_getitem_setitem_invalid_keys_raise(self):
        song = SongInfo()
        with self.assertRaises(KeyError): song['not_a_field']
        with self.assertRaises(KeyError): song['not_a_field'] = 1
    def test_contains_semantics(self):
        song = SongInfo(song_name='x')
        self.assertIn('song_name', song)
        self.assertNotIn('nope', song)
        self.assertNotIn(123, song)
        self.assertNotIn(None, song)
    def test_get_with_default(self):
        song = SongInfo(song_name='x')
        self.assertEqual(song.get('song_name'), 'x')
        self.assertEqual(song.get('missing', 'dft'), 'dft')
        self.assertIsNone(song.get('missing'))
    def test_update_merges_dict_and_kwargs_returns_self(self):
        song = SongInfo(song_name='x')
        returned = song.update({'ext': 'mp3'}, singers='周杰伦')
        self.assertIs(returned, song)
        self.assertEqual(song.ext, 'mp3')
        self.assertEqual(song.singers, '周杰伦')
    def test_update_ignores_unknown_fields_and_bad_data(self):
        song = SongInfo()
        song.update(None, song_name='a')
        self.assertEqual(song.song_name, 'a')
        song.update('not-a-dict', song_name='b', totally_unknown='v')
        self.assertEqual(song.song_name, 'b')
        self.assertFalse(hasattr(song, 'totally_unknown'))


'''TestSongInfoSerde'''
class TestSongInfoSerde(unittest.TestCase):
    def test_fromdict_ignores_unknown_keys(self):
        song = SongInfo.fromdict({'song_name': '晴天', 'singers': '周杰伦', 'whatever': 1})
        self.assertEqual(song.song_name, '晴天')
        self.assertEqual(song.singers, '周杰伦')
        self.assertFalse(hasattr(song, 'whatever'))
    def test_fromdict_recurses_into_episode_dicts(self):
        data = {'song_name': '电台', 'episodes': [{'song_name': 'e1', 'ext': 'mp3'}, {'song_name': 'e2', 'ext': 'm4a', 'unknown': True}]}
        song = SongInfo.fromdict(data)
        self.assertEqual(len(song.episodes), 2)
        self.assertIsInstance(song.episodes[0], SongInfo)
        self.assertEqual(song.episodes[0].song_name, 'e1')
        self.assertEqual(song.episodes[1].song_name, 'e2')
        self.assertFalse(hasattr(song.episodes[1], 'unknown'))
    def test_fromdict_keeps_episode_objects(self):
        eps = SongInfo(song_name='e1')
        song = SongInfo.fromdict({'song_name': 'p', 'episodes': [eps]})
        self.assertIs(song.episodes[0], eps)
    def test_todict_roundtrip(self):
        song = SongInfo(source='S', song_name='晴天', singers='周杰伦', ext='mp3', identifier='i1')
        data = song.todict()
        self.assertEqual(data['song_name'], '晴天')
        clone = SongInfo.fromdict(data)
        self.assertEqual(clone.song_name, '晴天')
        self.assertEqual(clone.identifier, 'i1')
        self.assertEqual(clone.ext, 'mp3')
    def test_todict_flattens_nested_episodes(self):
        song = SongInfo(song_name='p', episodes=[SongInfo(song_name='e1')])
        data = song.todict()
        self.assertIsInstance(data['episodes'][0], dict)
        self.assertEqual(data['episodes'][0]['song_name'], 'e1')


'''TestSongInfoSavePath'''
class TestSongInfoSavePath(unittest.TestCase):
    def setUp(self): self.tmpdir = tempfile.mkdtemp()
    def tearDown(self): shutil.rmtree(self.tmpdir, ignore_errors=True)
    def test_leading_dot_in_ext_is_stripped(self):
        song = SongInfo(song_name='晴天', identifier='id1', ext='.mp3', work_dir=self.tmpdir)
        self.assertEqual(os.path.basename(song.save_path), '晴天 - id1.mp3')
    def test_ext_without_dot_kept_as_is(self):
        song = SongInfo(song_name='晴天', identifier='id1', ext='flac', work_dir=self.tmpdir)
        self.assertEqual(os.path.basename(song.save_path), '晴天 - id1.flac')
    def test_illegal_characters_sanitized(self):
        song = SongInfo(song_name='a/b<c>*d?e', identifier='id1', ext='mp3', work_dir=self.tmpdir)
        basename = os.path.basename(song.save_path)
        for ch in '/:<>?*|': self.assertNotIn(ch, basename)
    def test_colliding_name_gets_counter_suffix(self):
        song = SongInfo(song_name='song', identifier='id1', ext='mp3', work_dir=self.tmpdir)
        first_path = song.save_path
        with open(first_path, 'w', encoding='utf-8') as fp: fp.write('occupied')
        second_path = SongInfo(song_name='song', identifier='id1', ext='mp3', work_dir=self.tmpdir).save_path
        self.assertTrue(os.path.basename(second_path).startswith('song - id1 (1)'))
        self.assertNotEqual(first_path, second_path)
    def test_explicit_save_path_is_respected(self):
        target = os.path.join(self.tmpdir, 'explicit.mp3')
        song = SongInfo(song_name='song', identifier='id1', ext='mp3', work_dir=self.tmpdir, _save_path=target)
        self.assertEqual(os.path.realpath(song.save_path), os.path.realpath(target))
    def test_save_path_null_sentinels_return_none(self):
        for sentinel in ('NULL', 'null', 'None', 'none', '   '):
            song = SongInfo(song_name='song', identifier='id1', ext='mp3', work_dir=self.tmpdir, _save_path=sentinel)
            self.assertIsNone(song.save_path)
    def test_oversized_name_truncated_under_path_limit(self):
        song = SongInfo(song_name='晴' * 300, identifier='id1', ext='mp3', work_dir=self.tmpdir)
        save_path = song.save_path
        self.assertLessEqual(len(save_path), 240)
        self.assertTrue(save_path.endswith('.mp3'))
        self.assertTrue(os.path.realpath(save_path).startswith(os.path.realpath(self.tmpdir)))
    def test_save_path_creates_missing_work_dir(self):
        nested = os.path.join(self.tmpdir, 'level1', 'level2')
        song = SongInfo(song_name='song', identifier='id1', ext='mp3', work_dir=nested)
        self.assertTrue(os.path.realpath(song.save_path).startswith(os.path.realpath(nested)))
        self.assertTrue(os.path.isdir(nested))
    def test_save_path_is_cached_after_first_access(self):
        song = SongInfo(song_name='song', identifier='id1', ext='mp3', work_dir=self.tmpdir)
        first = song.save_path
        self.assertEqual(song.save_path, first)


'''TestSongInfoDownloadUrlValidation'''
class TestSongInfoDownloadUrlValidation(unittest.TestCase):
    def test_no_url_is_invalid(self):
        self.assertFalse(SongInfo().with_valid_download_url)
    def test_http_url_with_ok_status_is_valid(self):
        song = SongInfo(download_url='http://example.com/a.mp3', download_url_status={'ok': True})
        self.assertTrue(song.with_valid_download_url)
    def test_http_url_without_ok_status_is_invalid(self):
        song = SongInfo(download_url='http://example.com/a.mp3', download_url_status={})
        self.assertFalse(song.with_valid_download_url)
    def test_non_http_url_string_is_invalid(self):
        song = SongInfo(download_url='ftp://example.com/a.mp3', download_url_status={'ok': True})
        self.assertFalse(song.with_valid_download_url)
    def test_downloaded_contents_short_circuit(self):
        song = SongInfo(download_url=None, downloaded_contents=b'abc')
        self.assertTrue(song.with_valid_download_url)
    def test_episodes_parent_valid_only_if_all_children_valid(self):
        good = SongInfo(download_url='http://a/1.mp3', download_url_status={'ok': True})
        bad = SongInfo()
        self.assertTrue(SongInfo(episodes=[good]).with_valid_download_url)
        self.assertFalse(SongInfo(episodes=[good, bad]).with_valid_download_url)


'''TestSongInfoLargerThan'''
class TestSongInfoLargerThan(unittest.TestCase):
    def test_compare_mb_sizes(self):
        big, small = SongInfo(file_size='10 MB'), SongInfo(file_size='5.5 MB')
        self.assertTrue(big.largerthan(small))
        self.assertFalse(small.largerthan(big))
    def test_invalid_or_missing_sizes_treated_as_zero(self):
        big = SongInfo(file_size='10 MB')
        broken, none_size = SongInfo(file_size='abc'), SongInfo(file_size=None)
        self.assertTrue(big.largerthan(broken))
        self.assertTrue(big.largerthan(none_size))
        self.assertFalse(broken.largerthan(none_size))
        self.assertFalse(broken.largerthan(broken))


'''TestSongInfoLegalizePathLength'''
class TestSongInfoLegalizePathLength(unittest.TestCase):
    def setUp(self): self.tmpdir = tempfile.mkdtemp()
    def tearDown(self): shutil.rmtree(self.tmpdir, ignore_errors=True)
    def test_null_sentinels_return_none(self):
        song = SongInfo()
        for sentinel in (None, '', 'NULL', 'null', 'None', 'none'):
            self.assertIsNone(song.legalizepathlength(sentinel))
    def test_keep_ext_by_default(self):
        song = SongInfo()
        out = song.legalizepathlength(os.path.join(self.tmpdir, 'song.flac'))
        self.assertTrue(out.endswith('.flac'))
    def test_keep_ext_false_drops_suffix(self):
        song = SongInfo()
        out = song.legalizepathlength(os.path.join(self.tmpdir, 'song.flac'), keep_ext=False)
        self.assertFalse(out.endswith('.flac'))
    def test_max_path_respected(self):
        song = SongInfo()
        long_stem = 'x' * 400
        out = song.legalizepathlength(os.path.join(self.tmpdir, f'{long_stem}.mp3'), max_path=120)
        self.assertLessEqual(len(out), 120)
        self.assertTrue(out.endswith('.mp3'))


if __name__ == '__main__':
    unittest.main()
