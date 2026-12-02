'''
Function:
    Tests for the tunefetch CLI (musicdl.musicdl): episode expansion, playlist collection,
    download-cart management, interactive command routing, download orchestration and the click entrypoint
Author:
    tunefetch contributors
License:
    PolyForm-Noncommercial-1.0.0 (inherited from musicdl)
'''
import os
import io
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch, Mock
from click.testing import CliRunner
from musicdl import __version__
from musicdl.modules import SongInfo
from musicdl.musicdl import MusicClient, MusicClientCMD, DEFAULT_OUTPUT_DIR


'''helpers'''
def makesong(song_name='晴天', singers='周杰伦', ext='mp3', file_size_bytes=9_600_000, duration_s=240, source='NeteaseMusicClient', identifier='n1', downloaded_contents=None):
    return SongInfo(source=source, song_name=song_name, singers=singers, ext=ext, file_size_bytes=file_size_bytes, duration_s=duration_s, identifier=identifier, downloaded_contents=downloaded_contents)

def makeclient(work_dir=None, no_open=True):
    return MusicClient(music_sources=['NeteaseMusicClient'], output_dir=work_dir or tempfile.mkdtemp(), no_open=no_open)


'''TestExpandEpisodes'''
class TestExpandEpisodes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = makeclient()
    def test_flat_items_passthrough(self):
        a, b = makesong(identifier='a'), makesong(identifier='b', song_name='夜曲')
        self.assertEqual(self.client.expandepisodes([a, b]), [a, b])
    def test_episodes_parent_expanded_via_selection(self):
        ep1, ep2 = makesong(identifier='e1', song_name='Ep1'), makesong(identifier='e2', song_name='Ep2')
        parent = makesong(identifier='p', song_name='电台')
        parent.episodes = [ep1, ep2]
        with patch.object(self.client, 'printandselectsearchresults', return_value=[ep1]) as mocked:
            result = self.client.expandepisodes([parent])
        mocked.assert_called_once_with({'NeteaseMusicClient': [ep1, ep2]})
        self.assertEqual(result, [ep1])
    def test_mixed_flat_and_episodes(self):
        flat = makesong(identifier='f')
        ep1 = makesong(identifier='e1', song_name='Ep1')
        parent = makesong(identifier='p', song_name='电台')
        parent.episodes = [ep1]
        with patch.object(self.client, 'printandselectsearchresults', return_value=[ep1]):
            result = self.client.expandepisodes([flat, parent])
        self.assertEqual(result, [flat, ep1])
    def test_episodes_no_selection_drops_parent(self):
        parent = makesong(identifier='p', song_name='电台')
        parent.episodes = [makesong(identifier='e1')]
        with patch.object(self.client, 'printandselectsearchresults', return_value=[]):
            self.assertEqual(self.client.expandepisodes([parent]), [])


'''TestCollectPlaylist'''
class TestCollectPlaylist(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = makeclient()
    def tearDown(self):
        self.client.cart.clear()
    def test_tracks_added_to_cart(self):
        s1, s2 = makesong(identifier='p1'), makesong(identifier='p2', song_name='夜曲')
        with patch.object(self.client, 'parseplaylist', return_value=[s1, s2]) as mocked_parse, patch.object(self.client, 'printandselectsearchresults', return_value=[s1]):
            self.client.collectplaylist('http://playlist/u')
        mocked_parse.assert_called_once_with(playlist_url='http://playlist/u')
        self.assertEqual(len(self.client.cart), 1)
        self.assertEqual(self.client.cart.items[0].identifier, 'p1')
    def test_empty_parse_warns_without_selection(self):
        with patch.object(self.client, 'parseplaylist', return_value=[]), patch.object(self.client, 'printandselectsearchresults', side_effect=AssertionError('should not select')) as mocked_select:
            self.client.collectplaylist('http://playlist/empty')
        mocked_select.assert_not_called()
        self.assertEqual(len(self.client.cart), 0)
    def test_no_selection_adds_nothing(self):
        s1 = makesong(identifier='p1')
        with patch.object(self.client, 'parseplaylist', return_value=[s1]), patch.object(self.client, 'printandselectsearchresults', return_value=[]):
            self.client.collectplaylist('http://playlist/u')
        self.assertEqual(len(self.client.cart), 0)


'''TestManageCart'''
class TestManageCart(unittest.TestCase):
    def setUp(self):
        self.client = makeclient()
        self.client.cart.add([makesong(identifier='c1'), makesong(identifier='c2', song_name='夜曲')])
    def tearDown(self):
        self.client.cart.clear()
    def test_empty_cart_prints_and_skips_input(self):
        self.client.cart.clear()
        with patch('builtins.input', side_effect=AssertionError('input should not be called')):
            self.client.managecart()
        self.assertEqual(len(self.client.cart), 0)
    def test_q_returns_without_download(self):
        with patch('builtins.input', return_value='q'), patch.object(self.client, 'download') as mocked_dl:
            self.client.managecart()
        mocked_dl.assert_not_called()
        self.assertEqual(len(self.client.cart), 2)
    def test_c_clears_cart(self):
        with patch('builtins.input', return_value='c'):
            self.client.managecart()
        self.assertEqual(len(self.client.cart), 0)
    def test_r_removes_selected_rows(self):
        with patch('builtins.input', return_value='r'), patch('musicdl.musicdl.cursorpickintable', return_value=['1']) as mocked_pick:
            self.client.managecart()
        mocked_pick.assert_called_once()
        self.assertEqual(len(self.client.cart), 1)
        self.assertEqual(self.client.cart.items[0].identifier, 'c2')
    def test_enter_downloads_and_removes_finished(self):
        finished = makesong(identifier='c1', downloaded_contents=[b'x'])
        with patch('builtins.input', return_value=''), patch.object(self.client, 'download', return_value=[finished]) as mocked_dl:
            self.client.managecart()
        mocked_dl.assert_called_once()
        self.assertEqual(len(self.client.cart), 1)
        self.assertEqual(self.client.cart.items[0].identifier, 'c2')


'''TestStartCmdUI'''
class TestStartCmdUI(unittest.TestCase):
    def setUp(self):
        self.client = makeclient()
        self.client.printbasicinfo = lambda: None
    def test_quality_command(self):
        with patch('builtins.input', side_effect=['quality lossless', 'q']):
            with self.assertRaises(SystemExit):
                self.client.startcmdui()
        self.assertEqual(self.client.quality_policy, 'lossless')
    def test_dir_command(self):
        target = os.path.join(tempfile.mkdtemp(), 'tf_target_dir')
        try:
            with patch('builtins.input', side_effect=['dir ' + target, 'q']):
                with self.assertRaises(SystemExit):
                    self.client.startcmdui()
            self.assertEqual(self.client.output_dir, os.path.abspath(target))
            for work_dir in self.client.work_dirs.values(): self.assertEqual(work_dir, os.path.abspath(target))
        finally:
            shutil.rmtree(target, ignore_errors=True)
    def test_cart_command_routes(self):
        self.client.managecart = Mock()
        with patch('builtins.input', side_effect=['cart', 'q']):
            with self.assertRaises(SystemExit):
                self.client.startcmdui()
        self.client.managecart.assert_called_once_with()
    def test_playlist_command_routes(self):
        self.client.collectplaylist = Mock()
        with patch('builtins.input', side_effect=['playlist http://u/1', 'q']):
            with self.assertRaises(SystemExit):
                self.client.startcmdui()
        self.client.collectplaylist.assert_called_once_with(url='http://u/1')
    def test_keyword_routes_to_searchandselect(self):
        self.client.searchandselect = Mock()
        with patch('builtins.input', side_effect=['晴天', 'q']):
            with self.assertRaises(SystemExit):
                self.client.startcmdui()
        self.client.searchandselect.assert_called_once_with(keyword='晴天')


'''TestSearchAndSelect'''
class TestSearchAndSelect(unittest.TestCase):
    def setUp(self):
        self.client = makeclient()
    def tearDown(self):
        self.client.cart.clear()
    def test_q_cancels_everything(self):
        songs = [makesong(identifier='s1')]
        self.client.search = lambda keyword: {'NeteaseMusicClient': songs}
        self.client.printandselectsearchresults = lambda search_results: songs
        with patch('builtins.input', return_value='q'), patch.object(self.client, 'download') as mocked_dl:
            self.client.searchandselect('test')
        mocked_dl.assert_not_called()
        self.assertEqual(len(self.client.cart), 0)
    def test_enter_downloads_selection(self):
        songs = [makesong(identifier='s1')]
        self.client.search = lambda keyword: {'NeteaseMusicClient': songs}
        self.client.printandselectsearchresults = lambda search_results: songs
        with patch('builtins.input', return_value=''), patch.object(self.client, 'download', return_value=songs) as mocked_dl:
            self.client.searchandselect('test')
        mocked_dl.assert_called_once()
        self.assertEqual(mocked_dl.call_args.kwargs.get('song_infos'), songs)
        self.assertEqual(len(self.client.cart), 0)


'''TestDownloadOrchestration'''
class TestDownloadOrchestration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = MusicClient(music_sources=['NeteaseMusicClient', 'KuwoMusicClient'], output_dir=tempfile.mkdtemp(), no_open=True)
    def test_download_groups_by_source(self):
        n1 = makesong(source='NeteaseMusicClient', identifier='n1')
        n2 = makesong(source='NeteaseMusicClient', identifier='n2', song_name='夜曲')
        k1 = makesong(source='KuwoMusicClient', identifier='k1')
        mock_n, mock_k = Mock(return_value=[n1]), Mock(return_value=[k1])
        self.client.music_clients['NeteaseMusicClient'].download = mock_n
        self.client.music_clients['KuwoMusicClient'].download = mock_k
        downloaded = self.client.download(song_infos=[n1, k1, n2])
        self.assertEqual(mock_n.call_count, 1)
        self.assertEqual(mock_k.call_count, 1)
        self.assertEqual(mock_n.call_args.kwargs.get('song_infos'), [n1, n2])
        self.assertEqual(mock_k.call_args.kwargs.get('song_infos'), [k1])
        self.assertEqual(downloaded, [n1, k1])
    def test_download_accepts_dict_input(self):
        n1 = makesong(source='NeteaseMusicClient', identifier='n1')
        self.client.music_clients['NeteaseMusicClient'].download = Mock(return_value=[n1])
        self.client.music_clients['KuwoMusicClient'].download = Mock(return_value=[])
        downloaded = self.client.download(song_infos={'NeteaseMusicClient': [n1], 'KuwoMusicClient': []})
        self.assertEqual(downloaded, [n1])


'''TestParsePlaylistShortCircuit'''
class TestParsePlaylistShortCircuit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = MusicClient(music_sources=['NeteaseMusicClient', 'KuwoMusicClient'], output_dir=tempfile.mkdtemp(), no_open=True)
    def test_first_successful_source_short_circuits(self):
        k1 = makesong(source='KuwoMusicClient', identifier='k1')
        mock_n, mock_k = Mock(return_value=[]), Mock(return_value=[k1])
        self.client.music_clients['NeteaseMusicClient'].parseplaylist = mock_n
        self.client.music_clients['KuwoMusicClient'].parseplaylist = mock_k
        self.assertEqual(self.client.parseplaylist('http://u/1'), [k1])
        self.assertEqual(mock_k.call_count, 1)
        self.assertIn(mock_n.call_count, (0, 1))
    def test_all_sources_fail_returns_empty(self):
        mock_n, mock_k = Mock(side_effect=Exception('boom')), Mock(return_value=[])
        self.client.music_clients['NeteaseMusicClient'].parseplaylist = mock_n
        self.client.music_clients['KuwoMusicClient'].parseplaylist = mock_k
        self.assertEqual(self.client.parseplaylist('http://u/1'), [])
        self.assertEqual(mock_n.call_count, 1)
        self.assertEqual(mock_k.call_count, 1)


'''TestProcessInputs'''
class TestProcessInputs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = makeclient()
    def test_quit_raises_systemexit(self):
        with patch('builtins.input', return_value='q'):
            with self.assertRaises(SystemExit):
                self.client.processinputs('tip')
    def test_restart_recurses_into_cmdui(self):
        with patch('builtins.input', side_effect=['r', 'q']):
            with self.assertRaises(SystemExit):
                self.client.processinputs('tip')
    def test_normal_input_passthrough(self):
        with patch('builtins.input', return_value='hello'):
            self.assertEqual(self.client.processinputs('tip'), 'hello')
    def test_prefix_prepended_to_tip(self):
        with patch('builtins.input', return_value='x') as mocked_input:
            self.client.processinputs('tip', prefix='\n>>')
        self.assertEqual(mocked_input.call_args.args[0], '\n>>tip')


'''TestClientBasics'''
class TestClientBasics(unittest.TestCase):
    def test_str_mentions_tunefetch_upstream_and_license(self):
        client = makeclient()
        text = str(client)
        for token in ('tunefetch', 'musicdl', 'PolyForm'): self.assertIn(token, text)
    def test_printbasicinfo_shows_version_and_policy(self):
        client = makeclient()
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            client.printbasicinfo()
        output = buffer.getvalue()
        self.assertIn('Tunefetch v%s' % __version__, output)
        self.assertIn('best', output)
    def test_invalid_music_sources_rejected(self):
        with self.assertRaises(AssertionError):
            MusicClient(music_sources=['NotARealClient'])


'''TestCliEntrypoint'''
class TestCliEntrypoint(unittest.TestCase):
    def setUp(self):
        self.runner = CliRunner()
    def test_help_lists_options(self):
        result = self.runner.invoke(MusicClientCMD, ['--help'])
        self.assertEqual(result.exit_code, 0)
        for token in ('--output', '--quality', '--to-cart', '--no-open', '--playlist-url'): self.assertIn(token, result.output)
    def test_version(self):
        result = self.runner.invoke(MusicClientCMD, ['--version'])
        self.assertEqual(result.exit_code, 0)
        self.assertIn('tunefetch, version %s' % __version__, result.output)
    def test_invalid_quality_choice_rejected(self):
        result = self.runner.invoke(MusicClientCMD, ['-q', 'flac8k'])
        self.assertNotEqual(result.exit_code, 0)
    def test_keyword_and_playlist_url_mutually_exclusive(self):
        result = self.runner.invoke(MusicClientCMD, ['-k', 'a', '-p', 'http://u/1'])
        self.assertNotEqual(result.exit_code, 0)


if __name__ == '__main__':
    unittest.main()
