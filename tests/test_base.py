'''
Function:
    Tests for BaseMusicClient orchestration logic using a stub concrete client (musicdl.modules.sources.base)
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
from unittest.mock import patch, MagicMock
from musicdl.modules import SongInfo, SongInfoUtils, BaseMusicClient


'''helpers'''
def makesong(identifier, song_name='晴天', singers='周杰伦', ext='mp3', download_url='http://example.com/audio.mp3', **kwargs):
    return SongInfo(source='DummyMusicClient', song_name=song_name, singers=singers, ext=ext, identifier=identifier, download_url=download_url, download_url_status={'ok': True}, **kwargs)


def makeepisode(identifier, **kwargs):
    return SongInfo(source='DummyMusicClient', song_name='e%s' % identifier, ext='mp3', identifier=identifier, download_url='http://example.com/e%s.mp3' % identifier, download_url_status={'ok': True}, **kwargs)


'''DummyMusicClient'''
class DummyMusicClient(BaseMusicClient):
    source = 'DummyMusicClient'
    def __init__(self, work_dir=None, **kwargs):
        super(DummyMusicClient, self).__init__(work_dir=work_dir or tempfile.mkdtemp(prefix='tf_dummy_'), **kwargs)
    def _constructsearchurls(self, keyword, rule=None, request_overrides=None):
        return ['http://dummy/search?kw=%s' % keyword]
    def _search(self, keyword='', search_url='', request_overrides=None, song_infos=None, progress=None, progress_id=0):
        song_infos.append(makesong('d1'))


'''TestRemoveduplicates'''
class TestRemoveduplicates(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.client = DummyMusicClient()
    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.client.work_dir, ignore_errors=True)
    def test_dedupe_by_identifier_keeps_first_occurrence(self):
        out = self.client._removeduplicates([makesong('x', song_name='a'), makesong('x', song_name='b'), makesong('y')])
        self.assertEqual([s.song_name for s in out], ['a', '晴天'])
        self.assertEqual([s.identifier for s in out], ['x', 'y'])
    def test_empty_list(self):
        self.assertEqual(self.client._removeduplicates([]), [])


'''TestConstructUniqueWorkdir'''
class TestConstructUniqueWorkdir(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.client = DummyMusicClient()
    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.client.work_dir, ignore_errors=True)
    def test_creates_timestamped_subdir(self):
        work_dir = self.client._constructuniqueworkdir('晴天')
        self.assertTrue(os.path.isdir(work_dir))
        self.assertIn('晴天', os.path.basename(work_dir))
        self.assertTrue(os.path.normpath(work_dir).startswith(os.path.normpath(os.path.join(self.client.work_dir, self.client.source))))
    def test_plain_subdir_without_timestamp(self):
        work_dir = self.client._constructuniqueworkdir('k', sort_by_search_kwd_and_time=False)
        self.assertEqual(os.path.normpath(work_dir), os.path.normpath(os.path.join(self.client.work_dir, self.client.source)))


'''TestSavetopkl'''
class TestSavetopkl(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.client = DummyMusicClient()
    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.client.work_dir, ignore_errors=True)
    def test_pickle_roundtrip(self):
        file_path = os.path.join(self.client.work_dir, 'data.pkl')
        self.client._savetopkl({'a': 1, 'b': ['x']}, file_path)
        with open(file_path, 'rb') as fp: self.assertEqual(pickle.load(fp), {'a': 1, 'b': ['x']})


'''TestSearchOrchestration'''
class TestSearchOrchestration(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.client = DummyMusicClient()
    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.client.work_dir, ignore_errors=True)
    def test_default_stub_search_returns_infos_with_workdir(self):
        results = self.client.search('kw')
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].identifier, 'd1')
        self.assertTrue(os.path.normpath(results[0].work_dir).startswith(os.path.normpath(self.client.work_dir)))
        self.assertTrue(os.path.isdir(results[0].work_dir))
        self.assertTrue(os.path.isfile(os.path.join(results[0].work_dir, 'search_results.pkl')))
    def test_search_dedupes_and_filters_invalid_download_urls(self):
        def fake_search(keyword, search_url, request_overrides, song_infos, progress):
            song_infos.extend([makesong('a'), makesong('a'), SongInfo(source='DummyMusicClient', song_name='broken', identifier='b')])
        with patch.object(DummyMusicClient, '_search', side_effect=fake_search):
            results = self.client.search('k')
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].identifier, 'a')
    def test_search_touches_episode_workdirs(self):
        parent = makesong('p', song_name='电台', singers='主播')
        parent.episodes = [makeepisode('e1')]
        with patch.object(DummyMusicClient, '_search', side_effect=lambda kw, url, ro, infos, progress: infos.append(parent)):
            results = self.client.search('k')
        self.assertEqual(len(results), 1)
        eps_dir = parent.episodes[0].work_dir
        self.assertTrue(os.path.isdir(eps_dir))
        self.assertIn('电台 - 主播', os.path.basename(eps_dir))
        self.assertTrue(eps_dir.startswith(parent.work_dir))
    def test_search_accepts_shared_progress_context(self):
        with patch.object(DummyMusicClient, '_search', side_effect=lambda kw, url, ro, infos, progress: infos.append(makesong('sp'))):
            results = self.client.search('k')
        self.assertEqual([s.identifier for s in results], ['sp'])


'''TestDownloadBranches'''
class TestDownloadBranches(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.client = DummyMusicClient()
    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.client.work_dir, ignore_errors=True)
    def test_http_with_downloaded_contents_writes_file(self):
        song = makesong('c1', downloaded_contents=b'hello world', work_dir=self.client.work_dir)
        out = self.client._download(song, downloaded_song_infos=[], progress=MagicMock(), auto_supplement_song=False)
        self.assertEqual(len(out), 1)
        with open(out[0].save_path, 'rb') as fp: self.assertEqual(fp.read(), b'hello world')
    def test_naive_http_download_writes_streamed_chunks(self):
        song = makesong('c2', work_dir=self.client.work_dir)
        fake_resp = MagicMock()
        fake_resp.headers = {'Content-Length': '11'}
        fake_resp.iter_content = lambda chunk_size: iter([b'hello', b' world'])
        with patch.object(self.client, 'get', return_value=fake_resp) as mocked_get:
            out = self.client._download(song, downloaded_song_infos=[], progress=MagicMock(), auto_supplement_song=False)
        self.assertEqual(len(out), 1)
        self.assertEqual(mocked_get.call_count, 1)
        with open(out[0].save_path, 'rb') as fp: self.assertEqual(fp.read(), b'hello world')
    def test_naive_http_download_falls_back_to_verify_false(self):
        song = makesong('c3', work_dir=self.client.work_dir)
        bad_resp = MagicMock()
        bad_resp.headers = {'Content-Length': '11'}
        bad_resp.raise_for_status.side_effect = Exception('ssl verification failed')
        good_resp = MagicMock()
        good_resp.headers = {'Content-Length': '11'}
        good_resp.iter_content = lambda chunk_size: iter([b'hello', b' world'])
        with patch.object(self.client, 'get', side_effect=[bad_resp, good_resp]) as mocked_get:
            out = self.client._download(song, downloaded_song_infos=[], progress=MagicMock(), auto_supplement_song=False)
        self.assertEqual(len(out), 1)
        self.assertEqual(mocked_get.call_count, 2)
        self.assertFalse(mocked_get.call_args_list[1].kwargs.get('verify', True))
    def test_hls_protocol_delegates_to_hls_downloader(self):
        song = makesong('c4', download_url='http://example.com/index.m3u8', protocol='HLS', work_dir=self.client.work_dir)
        with patch('musicdl.modules.sources.base.HLSDownloader') as mocked_hls:
            out = self.client._download(song, downloaded_song_infos=[], progress=MagicMock(), auto_supplement_song=False)
        self.assertEqual(len(out), 1)
        mocked_hls.return_value.download.assert_called_once()
    def test_unsupported_protocol_is_silently_skipped(self):
        song = makesong('c5', protocol='RTMP', work_dir=self.client.work_dir)
        out = self.client._download(song, downloaded_song_infos=[], progress=MagicMock(), auto_supplement_song=False)
        self.assertEqual(out, [])


'''TestDownloadOrchestration'''
class TestDownloadOrchestration(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.client = DummyMusicClient()
    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.client.work_dir, ignore_errors=True)
    def test_download_filters_by_valid_url_and_audio_ext(self):
        valid, bad_ext = makesong('v1', ext='mp3'), makesong('v2', ext='xyz')
        no_url = SongInfo(source='DummyMusicClient', song_name='n', singers='s', ext='mp3', identifier='v3')
        def fake_download(self, song_info, request_overrides, downloaded_song_infos, progress, song_progress_id, auto_supplement_song):
            downloaded_song_infos.append(song_info)
            return downloaded_song_infos
        with patch.object(DummyMusicClient, '_download', fake_download):
            out = self.client.download([valid, bad_ext, no_url], auto_supplement_song=False)
        self.assertEqual([s.identifier for s in out], ['v1'])
    def test_download_writes_results_pkl_for_downloaded_workdir(self):
        song = makesong('v4', ext='mp3', work_dir=self.client.work_dir)
        def fake_download(self, song_info, request_overrides, downloaded_song_infos, progress, song_progress_id, auto_supplement_song):
            downloaded_song_infos.append(song_info)
            return downloaded_song_infos
        with patch.object(DummyMusicClient, '_download', fake_download):
            self.client.download([song], auto_supplement_song=False)
        self.assertTrue(os.path.isfile(os.path.join(self.client.work_dir, 'download_results.pkl')))


'''TestGetPostRequests'''
class TestGetPostRequests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.client = DummyMusicClient(max_retries=2)
    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.client.work_dir, ignore_errors=True)
    def test_get_success_first_try(self):
        resp = MagicMock()
        with patch.object(self.client, '_initsession'), patch.object(self.client, 'session') as mocked_session:
            mocked_session.get.return_value = resp
            out = self.client.get('http://x', stream=True)
        self.assertIs(out, resp)
        self.assertEqual(mocked_session.get.call_count, 1)
    def test_get_retries_then_returns_last_resp(self):
        resp = MagicMock()
        resp.raise_for_status.side_effect = Exception('boom')
        with patch.object(self.client, '_initsession'), patch.object(self.client, 'session') as mocked_session:
            mocked_session.get.return_value = resp
            out = self.client.get('http://x')
        self.assertIs(out, resp)
        self.assertEqual(mocked_session.get.call_count, 2)
    def test_get_injects_default_cookies(self):
        self.client.default_cookies = {'k': 'v'}
        resp = MagicMock()
        with patch.object(self.client, '_initsession'), patch.object(self.client, 'session') as mocked_session:
            mocked_session.get.return_value = resp
            self.client.get('http://x')
        self.assertEqual(mocked_session.get.call_args.kwargs['cookies'], {'k': 'v'})
    def test_post_success_first_try(self):
        resp = MagicMock()
        with patch.object(self.client, '_initsession'), patch.object(self.client, 'session') as mocked_session:
            mocked_session.post.return_value = resp
            out = self.client.post('http://x', data={'a': 1})
        self.assertIs(out, resp)
        mocked_session.post.assert_called_once()
    def test_post_gives_up_after_max_retries(self):
        resp = MagicMock()
        resp.raise_for_status.side_effect = Exception('boom')
        with patch.object(self.client, '_initsession'), patch.object(self.client, 'session') as mocked_session:
            mocked_session.post.return_value = resp
            out = self.client.post('http://x')
        self.assertIs(out, resp)
        self.assertEqual(mocked_session.post.call_count, 2)


'''TestAutosetProxies'''
class TestAutosetProxies(unittest.TestCase):
    def test_disabled_returns_empty_dict(self):
        client = DummyMusicClient()
        try: self.assertEqual(client._autosetproxies(), {})
        finally: shutil.rmtree(client.work_dir, ignore_errors=True)


'''TestGetPostAdvanced'''
class TestGetPostAdvanced(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.client = DummyMusicClient(max_retries=2)
    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.client.work_dir, ignore_errors=True)
    def test_get_returns_none_when_session_always_raises(self):
        with patch.object(self.client, '_initsession'), patch.object(self.client, 'session') as mocked_session:
            mocked_session.get.side_effect = ConnectionError('network unreachable')
            self.assertIsNone(self.client.get('http://x'))
        self.assertEqual(mocked_session.get.call_count, 2)
    def test_get_explicit_proxies_forwarded_and_no_autoset(self):
        proxies = {'http': 'http://proxy:1'}
        with patch.object(self.client, '_initsession'), patch.object(self.client, 'session') as mocked_session, patch.object(self.client, '_autosetproxies') as mocked_auto:
            mocked_session.get.return_value = MagicMock()
            self.client.get('http://x', proxies=proxies)
        self.assertEqual(mocked_session.get.call_args.kwargs['proxies'], proxies)
        mocked_auto.assert_not_called()
    def test_get_falls_back_to_autosetproxies(self):
        with patch.object(self.client, '_initsession'), patch.object(self.client, 'session') as mocked_session, patch.object(self.client, '_autosetproxies', return_value={'https': 'http://auto:2'}):
            mocked_session.get.return_value = MagicMock()
            self.client.get('http://x')
        self.assertEqual(mocked_session.get.call_args.kwargs['proxies'], {'https': 'http://auto:2'})
    def test_get_injects_impersonate_only_when_enabled(self):
        resp = MagicMock()
        with patch.object(self.client, '_initsession'), patch.object(self.client, 'session') as mocked_session:
            mocked_session.get.return_value = resp
            self.client.get('http://x')
        self.assertNotIn('impersonate', mocked_session.get.call_args.kwargs)
        cc_client = DummyMusicClient(enable_search_curl_cffi=True)
        try:
            with patch.object(cc_client, '_initsession'), patch.object(cc_client, 'session') as cc_session:
                cc_session.get.return_value = resp
                cc_client.get('http://x')
            self.assertIn(cc_session.get.call_args.kwargs['impersonate'], cc_client.cc_impersonates)
        finally: shutil.rmtree(cc_client.work_dir, ignore_errors=True)
    def test_get_explicit_cookies_preserved(self):
        with patch.object(self.client, '_initsession'), patch.object(self.client, 'session') as mocked_session:
            mocked_session.get.return_value = MagicMock()
            self.client.get('http://x', cookies={'session': 'abc'})
        self.assertEqual(mocked_session.get.call_args.kwargs['cookies'], {'session': 'abc'})
    def test_get_maintain_session_skips_reinit(self):
        client = DummyMusicClient(maintain_session=True)
        try:
            with patch.object(client, '_initsession') as mocked_init, patch.object(client, 'session') as mocked_session:
                mocked_session.get.return_value = MagicMock()
                client.get('http://x')
            mocked_init.assert_not_called()
        finally: shutil.rmtree(client.work_dir, ignore_errors=True)
    def test_get_random_update_ua_updates_headers(self):
        client = DummyMusicClient(random_update_ua=True, max_retries=1)
        try:
            with patch.object(client, '_initsession'), patch.object(client, 'session') as mocked_session:
                mocked_session.get.return_value = MagicMock()
                client.get('http://x')
            mocked_session.headers.update.assert_called_once()
        finally: shutil.rmtree(client.work_dir, ignore_errors=True)
    def test_post_forwards_data_json_and_params(self):
        with patch.object(self.client, '_initsession'), patch.object(self.client, 'session') as mocked_session:
            mocked_session.post.return_value = MagicMock()
            self.client.post('http://x', data={'a': 1}, json={'b': 2}, params={'c': 3})
        kwargs = mocked_session.post.call_args.kwargs
        self.assertEqual(kwargs['data'], {'a': 1})
        self.assertEqual(kwargs['json'], {'b': 2})
        self.assertEqual(kwargs['params'], {'c': 3})


'''TestDownloadHTTPDetails'''
class TestDownloadHTTPDetails(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.client = DummyMusicClient()
    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.client.work_dir, ignore_errors=True)
    def test_default_download_headers_cookies_forwarded(self):
        song = makesong('h1', work_dir=self.client.work_dir, default_download_headers={'X-Token': 't'}, default_download_cookies={'sid': '9'})
        fake_resp = MagicMock()
        fake_resp.headers = {'Content-Length': '2'}
        fake_resp.iter_content = lambda chunk_size: iter([b'ok'])
        with patch.object(self.client, 'get', return_value=fake_resp) as mocked_get:
            out = self.client._download(song, downloaded_song_infos=[], progress=MagicMock(), auto_supplement_song=False)
        self.assertEqual(len(out), 1)
        self.assertEqual(mocked_get.call_args.kwargs['headers'], {'X-Token': 't'})
        self.assertEqual(mocked_get.call_args.kwargs['cookies'], {'sid': '9'})
    def test_http_failure_returns_empty_list(self):
        song = makesong('h2', work_dir=self.client.work_dir)
        with patch.object(self.client, 'get', side_effect=Exception('always fails')):
            out = self.client._download(song, downloaded_song_infos=[], progress=MagicMock(), auto_supplement_song=False)
        self.assertEqual(out, [])
    def test_auto_supplement_song_invokes_utils(self):
        song = makesong('h3', work_dir=self.client.work_dir)
        fake_resp = MagicMock()
        fake_resp.headers = {'Content-Length': '2'}
        fake_resp.iter_content = lambda chunk_size: iter([b'ok'])
        with patch.object(self.client, 'get', return_value=fake_resp), patch.object(SongInfoUtils, 'supplsonginfothensavelyricsthenwritetags', return_value=song) as mocked_sup:
            out = self.client._download(song, downloaded_song_infos=[], progress=MagicMock(), auto_supplement_song=True)
        mocked_sup.assert_called_once()
        self.assertEqual(out[0], song)
    def test_download_all_invalid_returns_empty(self):
        bad = SongInfo(source='DummyMusicClient', song_name='n', singers='s', ext='mp3', identifier='z')
        out = self.client.download([bad], auto_supplement_song=False)
        self.assertEqual(out, [])


if __name__ == '__main__':
    unittest.main()
