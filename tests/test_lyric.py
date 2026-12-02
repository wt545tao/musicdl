'''
Function:
    Tests for lyric utils (musicdl.modules.utils.lyric)
Author:
    tunefetch contributors
License:
    PolyForm-Noncommercial-1.0.0 (inherited from musicdl)
'''
import unittest
from unittest.mock import patch
from musicdl.modules.utils.lyric import cleanlrc, fractoseconds, extractdurationsecondsfromlrc, WhisperLRC, LyricSearchClient


'''TestCleanLrc'''
class TestCleanLrc(unittest.TestCase):
    def test_removes_pure_timestamp_lines(self):
        text = '[00:01.02]\n[00:03.04]\n[01:02:03.456]\nhello\n'
        self.assertEqual(cleanlrc(text), 'hello')
    def test_keeps_lyric_lines_with_timestamp_prefix(self):
        self.assertEqual(cleanlrc('[00:01.02]hello'), '[00:01.02]hello')
    def test_keeps_metadata_tags(self):
        self.assertEqual(cleanlrc('[ti:晴天]\n[by:me]\nword'), '[ti:晴天]\n[by:me]\nword')
    def test_crlf_normalized(self):
        self.assertEqual(cleanlrc('a\r\nb\rc'), 'a\nb\nc')
    def test_strips_zero_width_and_whitespace_edges(self):
        self.assertEqual(cleanlrc('\ufeffhello\u200b'), 'hello')
        self.assertEqual(cleanlrc('\u00a0 hi \t'), 'hi')
        self.assertEqual(cleanlrc('\ufeff[00:12.00]'), '')
    def test_empty_lines_dropped(self):
        self.assertEqual(cleanlrc('\n\n  \n\ta \n\n'), 'a')
    def test_non_string_input_coerced(self):
        self.assertEqual(cleanlrc(''), '')
        self.assertEqual(cleanlrc(None), '')


'''TestFractoSeconds'''
class TestFractoSeconds(unittest.TestCase):
    def test_empty_and_none(self):
        self.assertEqual(fractoseconds(''), 0.0)
        self.assertEqual(fractoseconds(None), 0.0)
    def test_single_and_multi_digits(self):
        self.assertEqual(fractoseconds('5'), 0.5)
        self.assertEqual(fractoseconds('123'), 0.123)
        self.assertEqual(fractoseconds('0'), 0.0)


'''TestExtractDurationSecondsFromLrc'''
class TestExtractDurationSecondsFromLrc(unittest.TestCase):
    def test_none_and_sentinels(self):
        for bad in (None, '', 'NULL', 'None', 'none'):
            self.assertIsNone(extractdurationsecondsfromlrc(bad))
    def test_takes_max_timestamp(self):
        lrc = '[00:01.5]a\n[01:02:03.456]b\n[00:10]c'
        self.assertAlmostEqual(extractdurationsecondsfromlrc(lrc), 3723.456)
    def test_without_hours(self):
        self.assertAlmostEqual(extractdurationsecondsfromlrc('[02:03.250]x'), 123.25)
    def test_no_timestamps_returns_none(self):
        self.assertIsNone(extractdurationsecondsfromlrc('plain lyrics only'))
    def test_millisecond_precision(self):
        self.assertAlmostEqual(extractdurationsecondsfromlrc('[00:00.001]x'), 0.001)


'''TestWhisperLRCPure'''
class TestWhisperLRCPure(unittest.TestCase):
    def test_timestamp_formatting(self):
        self.assertEqual(WhisperLRC.timestamp(0), '[00:00.00]')
        self.assertEqual(WhisperLRC.timestamp(65.5), '[01:05.50]')
        self.assertEqual(WhisperLRC.timestamp(-1), '[00:00.00]')
        self.assertEqual(WhisperLRC.timestamp(125.456), '[02:05.46]')
    def test_missing_faster_whisper_disables_model(self):
        with patch('musicdl.modules.utils.lyric.optionalimportfrom', return_value=None) as mocked:
            client = WhisperLRC()
        mocked.assert_called_once_with('faster_whisper', 'WhisperModel')
        self.assertIsNone(client.whisper_model)
        with self.assertRaises(AssertionError):
            client.fromfilepath('whatever.m4a')
        with self.assertRaises(AssertionError):
            client.fromurl('http://example.com/a.mp3')


'''TestLyricSearchClient'''
class TestLyricSearchClient(unittest.TestCase):
    def test_short_circuits_on_first_hit(self):
        calls = []
        def first(track_name, artist_name, request_overrides=None):
            calls.append('first')
            return {'id': 1}, 'LYRIC1'
        def second(track_name, artist_name, request_overrides=None):
            calls.append('second')
            return {'id': 2}, 'LYRIC2'
        with patch.object(LyricSearchClient, 'searchbylrclibapig', staticmethod(first)), patch.object(LyricSearchClient, 'searchbylrclibapis', staticmethod(second)):
            result, lyric = LyricSearchClient.search('song', 'artist', request_overrides={'timeout': 1})
        self.assertEqual(calls, ['first'])
        self.assertEqual(result, {'id': 1})
        self.assertEqual(lyric, 'LYRIC1')
    def test_falls_back_to_second_api_on_exception(self):
        def boom(track_name, artist_name, request_overrides=None):
            raise RuntimeError('network down')
        def ok(track_name, artist_name, request_overrides=None):
            return {'id': 2}, 'LYRIC2'
        with patch.object(LyricSearchClient, 'searchbylrclibapig', staticmethod(boom)), patch.object(LyricSearchClient, 'searchbylrclibapis', staticmethod(ok)):
            result, lyric = LyricSearchClient.search('song', 'artist')
        self.assertEqual((result, lyric), ({'id': 2}, 'LYRIC2'))
    def test_all_null_returns_null_sentinel(self):
        def null(track_name, artist_name, request_overrides=None):
            return {'x': 1}, 'NULL'
        with patch.object(LyricSearchClient, 'searchbylrclibapig', staticmethod(null)), patch.object(LyricSearchClient, 'searchbylrclibapis', staticmethod(null)):
            result, lyric = LyricSearchClient.search('song', 'artist')
        self.assertEqual(result, {'x': 1})
        self.assertEqual(lyric, 'NULL')
    def test_all_exceptions_return_null(self):
        def boom(track_name, artist_name, request_overrides=None):
            raise ValueError('bad')
        with patch.object(LyricSearchClient, 'searchbylrclibapig', staticmethod(boom)), patch.object(LyricSearchClient, 'searchbylrclibapis', staticmethod(boom)):
            self.assertEqual(LyricSearchClient.search('song', 'artist'), ({}, 'NULL'))
    def test_accepts_callable_in_allowed_apis(self):
        def custom(track_name, artist_name, request_overrides=None):
            return {'src': 'custom'}, 'CUSTOM'
        result, lyric = LyricSearchClient.search('song', 'artist', allowed_lyric_apis=(custom,))
        self.assertEqual((result, lyric), ({'src': 'custom'}, 'CUSTOM'))
    def test_args_forwarded_to_api(self):
        seen = {}
        def spy(track_name, artist_name, request_overrides=None):
            seen.update(track_name=track_name, artist_name=artist_name, request_overrides=request_overrides)
            return {}, 'NULL'
        with patch.object(LyricSearchClient, 'searchbylrclibapig', staticmethod(spy)), patch.object(LyricSearchClient, 'searchbylrclibapis', staticmethod(spy)):
            LyricSearchClient.search('晴天', '周杰伦', request_overrides={'timeout': 5})
        self.assertEqual(seen, {'track_name': '晴天', 'artist_name': '周杰伦', 'request_overrides': {'timeout': 5}})


if __name__ == '__main__':
    unittest.main()
