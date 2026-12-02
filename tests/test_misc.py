'''
Function:
    Tests for common utils (musicdl.modules.utils.misc) and console helpers (musicdl.modules.utils.logger)
Author:
    tunefetch contributors
License:
    PolyForm-Noncommercial-1.0.0 (inherited from musicdl)
'''
import io
import os
import shutil
import tempfile
import unittest
import contextlib
from unittest.mock import MagicMock
import requests
from requests.structures import CaseInsensitiveDict
from musicdl.modules import IOUtils, legalizestring, resp2json, isvalidresp, safeextractfromdict, hashablesth, dedupkeeporder, searchdictbykey, usesearchheaderscookies, usedownloadheaderscookies, useparseheaderscookies, smarttrunctable, colorize
from musicdl.modules.utils.misc import AudioLinkTester
from musicdl.modules.utils.logger import printfullline, printtable, stripansi, dispwidth, normalizeforconsole, truncatebydispwidth


'''TestLegalizeString'''
class TestLegalizeString(unittest.TestCase):
    def test_empty_inputs_return_null_string(self):
        self.assertEqual(legalizestring(''), 'NULL')
        self.assertEqual(legalizestring(None), 'NULL')
    def test_html_entities_unescaped_and_tags_stripped(self):
        # lxml swallows a standalone "&" with no surrounding text; entity handling is verified with text context
        self.assertEqual(legalizestring('&amp;'), 'NULL')
        self.assertEqual(legalizestring('a &amp; b'), 'a & b')
        self.assertEqual(legalizestring('&lt;b&gt;hi&lt;/b&gt;'), 'hi')
    def test_emoji_and_control_chars_removed(self):
        self.assertEqual(legalizestring('晴天\u200b🎶\x07'), '晴天')
    def test_whitespace_collapsed(self):
        self.assertEqual(legalizestring('  a   b  '), 'a b')
    def test_max_len_enforced(self):
        self.assertLessEqual(len(legalizestring('a' * 400, max_len=100)), 100)


'''TestResp2Json'''
class TestResp2Json(unittest.TestCase):
    @staticmethod
    def makere(text):
        resp = requests.Response()
        resp._content = text.encode('utf-8')
        resp.status_code = 200
        return resp
    def test_valid_json(self):
        self.assertEqual(resp2json(self.makere('{"a": 1}')), {'a': 1})
    def test_broken_json_repaired(self):
        self.assertEqual(resp2json(self.makere("{'a': 1,}")).get('a'), 1)
    def test_non_response_object_returns_empty_dict(self):
        self.assertEqual(resp2json('not a response'), {})


'''TestIsValidResp'''
class TestIsValidResp(unittest.TestCase):
    @staticmethod
    def makere(status_code):
        resp = requests.Response()
        resp.status_code = status_code
        return resp
    def test_valid_status_codes(self):
        self.assertTrue(isvalidresp(self.makere(200)))
        self.assertTrue(isvalidresp(self.makere(206)))
    def test_invalid_status_codes(self):
        self.assertFalse(isvalidresp(self.makere(500)))
        self.assertFalse(isvalidresp(self.makere(404)))
    def test_non_response_object(self):
        self.assertFalse(isvalidresp('nope'))
    def test_custom_valid_codes(self):
        self.assertTrue(isvalidresp(self.makere(302), valid_status_codes=[302]))


'''TestSafeExtractFromDict'''
class TestSafeExtractFromDict(unittest.TestCase):
    def test_nested_access(self):
        data = {'a': {'b': [{'c': 7}]}}
        self.assertEqual(safeextractfromdict(data, ['a', 'b', 0, 'c']), 7)
    def test_missing_keys_return_default(self):
        data = {'a': {'b': 1}}
        self.assertIsNone(safeextractfromdict(data, ['a', 'x', 'y']))
        self.assertEqual(safeextractfromdict(data, ['missing'], 'dft'), 'dft')
    def test_non_container_input(self):
        self.assertIsNone(safeextractfromdict(None, ['a']))
        self.assertEqual(safeextractfromdict('flat', ['a'], 'dft'), 'dft')


'''TestHashablesDedupAndSearch'''
class TestHashablesDedupAndSearch(unittest.TestCase):
    def test_hashablesth_sorts_dict_keys_and_converts_containers(self):
        self.assertEqual(hashablesth({'b': 1, 'a': [1, 2]}), (('a', (1, 2)), ('b', 1)))
        self.assertEqual(hashablesth({1, 2}), (1, 2))
    def test_dedupkeeporder_primitives_and_dicts(self):
        self.assertEqual(dedupkeeporder([1, 2, 1, 3, 2]), [1, 2, 3])
        self.assertEqual(dedupkeeporder([{'a': 1}, {'a': 1}, {'b': 2}]), [{'a': 1}, {'b': 2}])
    def test_searchdictbykey_recursive(self):
        obj = {'x': 1, 'nested': {'x': 2, 'items': [{'x': 3}, {'y': 4}]}}
        self.assertEqual(searchdictbykey(obj, 'x'), [1, 2, 3])
        self.assertEqual(searchdictbykey(obj, ['y']), [4])
        self.assertEqual(searchdictbykey(obj, 'missing'), [])


'''FakeClient'''
class FakeClient():
    def __init__(self, with_initsession=True):
        self.default_headers = {}
        self.default_search_headers = {'s': '1'}
        self.default_parse_headers = {'p': '1'}
        self.default_download_headers = {'d': '1'}
        self.default_cookies = {}
        self.default_search_cookies = {'sc': '1'}
        self.default_parse_cookies = {'pc': '1'}
        self.default_download_cookies = {'dc': '1'}
        self.enable_curl_cffi = False
        self.enable_search_curl_cffi = True
        self.enable_parse_curl_cffi = False
        self.enable_download_curl_cffi = False
        self.initsession_calls = 0
        if with_initsession: self._initsession = self.countinitsession
    def countinitsession(self): self.initsession_calls += 1


'''TestHeaderCookieDecorators'''
class TestHeaderCookieDecorators(unittest.TestCase):
    @staticmethod
    def decorated(captured):
        @usesearchheaderscookies
        def search_method(self, *args, **kwargs):
            captured['headers'], captured['cookies'], captured['curl'] = self.default_headers, self.default_cookies, self.enable_curl_cffi
        @usedownloadheaderscookies
        def download_method(self, *args, **kwargs):
            captured['headers'], captured['cookies'], captured['curl'] = self.default_headers, self.default_cookies, self.enable_curl_cffi
        @useparseheaderscookies
        def parse_method(self, *args, **kwargs):
            captured['headers'], captured['cookies'], captured['curl'] = self.default_headers, self.default_cookies, self.enable_curl_cffi
        return search_method, download_method, parse_method
    def test_search_decorator_switches_context(self):
        client = FakeClient(); captured = {}
        search_method, _, _ = self.decorated(captured)
        search_method(client)
        self.assertEqual(captured, {'headers': {'s': '1'}, 'cookies': {'sc': '1'}, 'curl': True})
        self.assertEqual(client.initsession_calls, 1)
    def test_download_decorator_switches_context(self):
        client = FakeClient(); captured = {}
        _, download_method, _ = self.decorated(captured)
        download_method(client)
        self.assertEqual(captured, {'headers': {'d': '1'}, 'cookies': {'dc': '1'}, 'curl': False})
    def test_parse_decorator_switches_context(self):
        client = FakeClient(); captured = {}
        _, _, parse_method = self.decorated(captured)
        parse_method(client)
        self.assertEqual(captured, {'headers': {'p': '1'}, 'cookies': {'pc': '1'}, 'curl': False})
    def test_decorators_tolerate_missing_initsession(self):
        bare = FakeClient(with_initsession=False)
        captured = {}
        search_method, download_method, parse_method = self.decorated(captured)
        self.assertIsNone(search_method(bare))
        self.assertIsNone(download_method(bare))
        self.assertIsNone(parse_method(bare))


'''TestIOUtils'''
class TestIOUtils(unittest.TestCase):
    def setUp(self): self.tmpdir = tempfile.mkdtemp()
    def tearDown(self): shutil.rmtree(self.tmpdir, ignore_errors=True)
    def test_touchdir_creates_nested_dirs(self):
        nested = os.path.join(self.tmpdir, 'a', 'b')
        IOUtils.touchdir(nested)
        self.assertTrue(os.path.isdir(nested))
    def test_touchdir_idempotent(self):
        IOUtils.touchdir(self.tmpdir)
        IOUtils.touchdir(self.tmpdir)
        self.assertTrue(os.path.isdir(self.tmpdir))
    def test_replacefile_overwrites_existing_dest(self):
        src, dest = os.path.join(self.tmpdir, 'src.txt'), os.path.join(self.tmpdir, 'dest.txt')
        with open(src, 'w', encoding='utf-8') as fp: fp.write('data')
        with open(dest, 'w', encoding='utf-8') as fp: fp.write('old')
        IOUtils.replacefile(src, dest)
        self.assertFalse(os.path.exists(src))
        with open(dest, 'r', encoding='utf-8') as fp: self.assertEqual(fp.read(), 'data')
    def test_replacefile_moves_into_missing_dest(self):
        src, dest = os.path.join(self.tmpdir, 'src2.txt'), os.path.join(self.tmpdir, 'sub', 'dest2.txt')
        os.makedirs(os.path.dirname(dest))
        with open(src, 'w', encoding='utf-8') as fp: fp.write('data2')
        IOUtils.replacefile(src, dest)
        self.assertFalse(os.path.exists(src))
        self.assertTrue(os.path.isfile(dest))


'''TestAudioLinkTesterHelpers'''
class TestAudioLinkTesterHelpers(unittest.TestCase):
    def test_normalizectype(self):
        self.assertEqual(AudioLinkTester.normalizectype('Audio/FLAC; charset=binary'), 'audio/flac')
        self.assertIsNone(AudioLinkTester.normalizectype(None))
        self.assertIsNone(AudioLinkTester.normalizectype(''))
    def test_isaudiomime(self):
        self.assertTrue(AudioLinkTester.isaudiomime('audio/mp3'))
        self.assertTrue(AudioLinkTester.isaudiomime('application/octet-stream'))
        self.assertTrue(AudioLinkTester.isaudiomime('application/vnd.apple.mpegurl'))
        self.assertFalse(AudioLinkTester.isaudiomime('text/html'))
        self.assertFalse(AudioLinkTester.isaudiomime(None))
    def test_normalizeext_aliases_and_dots(self):
        self.assertEqual(AudioLinkTester.normalizeext('.FLAC'), 'flac')
        self.assertEqual(AudioLinkTester.normalizeext('x-m4a'), 'm4a')
        self.assertEqual(AudioLinkTester.normalizeext('mpeg'), 'mp3')
        self.assertIsNone(AudioLinkTester.normalizeext(''))
        self.assertIsNone(AudioLinkTester.normalizeext(None))
    def test_isvalidaudioext(self):
        self.assertTrue(AudioLinkTester.isvalidaudioext('mp3'))
        self.assertTrue(AudioLinkTester.isvalidaudioext('.flac'))
        self.assertFalse(AudioLinkTester.isvalidaudioext('exe'))
        self.assertFalse(AudioLinkTester.isvalidaudioext(None))
    def test_parsesizefromheaders(self):
        self.assertEqual(AudioLinkTester.parsesizefromheaders(CaseInsensitiveDict({'Content-Length': '1024'})), 1024)
        self.assertEqual(AudioLinkTester.parsesizefromheaders(CaseInsensitiveDict({'Content-Range': 'bytes 0-99/2048'})), 2048)
        self.assertIsNone(AudioLinkTester.parsesizefromheaders(CaseInsensitiveDict({})))
        self.assertIsNone(AudioLinkTester.parsesizefromheaders(CaseInsensitiveDict({'Content-Length': 'abc'})))
    def test_extractsuffixfromurl(self):
        self.assertEqual(AudioLinkTester.extractsuffixfromurl('http://a/b/song.flac?token=1'), 'flac')
        self.assertIsNone(AudioLinkTester.extractsuffixfromurl('http://a/b/noext'))
        self.assertIsNone(AudioLinkTester.extractsuffixfromurl('http://a/b/'))
        self.assertIsNone(AudioLinkTester.extractsuffixfromurl(None))
    def test_extractfilenamefromcd(self):
        self.assertEqual(AudioLinkTester.extractfilenamefromcd('attachment; filename="song.mp3"'), 'song.mp3')
        self.assertEqual(AudioLinkTester.extractfilenamefromcd("attachment; filename*=UTF-8''%E6%99%B4%E5%A4%A9.mp3"), '晴天.mp3')
        self.assertIsNone(AudioLinkTester.extractfilenamefromcd(None))
        self.assertIsNone(AudioLinkTester.extractfilenamefromcd('attachment'))
    def test_byte2mb(self):
        self.assertEqual(AudioLinkTester.byte2mb(1048576), '1.0 MB')
        self.assertEqual(AudioLinkTester.byte2mb(0), 'NULL')
        self.assertEqual(AudioLinkTester.byte2mb('abc'), 'NULL')
        self.assertEqual(AudioLinkTester.byte2mb(None), 'NULL')
    def test_chooseaudioextfromffprobeoutput(self):
        self.assertEqual(AudioLinkTester.chooseaudioextfromffprobeoutput('flac'), '.flac')
        self.assertEqual(AudioLinkTester.chooseaudioextfromffprobeoutput('aac'), '.m4a')
        self.assertEqual(AudioLinkTester.chooseaudioextfromffprobeoutput('pcm_s16le'), '.wav')
        self.assertEqual(AudioLinkTester.chooseaudioextfromffprobeoutput(None), '.mka')
        self.assertEqual(AudioLinkTester.chooseaudioextfromffprobeoutput('unknowncodec'), '.mka')
    def test_sampleresponsebytes(self):
        resp = MagicMock()
        resp.iter_content.return_value = iter([b'1234', b'5678', b'', b'9'])
        self.assertEqual(AudioLinkTester.sampleresponsebytes(resp, max_bytes=6), b'123456')
    def test_buildrequestkwargs_defaults(self):
        tester = AudioLinkTester(headers={'User-Agent': 'ua'}, cookies={'c': '1'}, verify=False)
        kwargs = tester.buildrequestkwargs()
        self.assertFalse(kwargs['verify'])
        self.assertEqual(kwargs['headers']['User-Agent'], 'ua')
        self.assertEqual(kwargs['cookies'], {'c': '1'})
        self.assertIn('timeout', kwargs)


'''TestConsoleHelpers'''
class TestConsoleHelpers(unittest.TestCase):
    def test_colorize_known_and_unknown_colors(self):
        self.assertEqual(colorize('x', 'red'), '\033[31mx\033[0m')
        self.assertEqual(colorize('x', 'notacolor'), 'x')
    def test_stripansi_and_dispwidth(self):
        self.assertEqual(stripansi('\033[31mabc\033[0m'), 'abc')
        self.assertEqual(dispwidth('ab'), 2)
        self.assertEqual(dispwidth(None), 0)
        self.assertGreater(dispwidth('晴天'), 2)
    def test_normalizeforconsole(self):
        self.assertEqual(normalizeforconsole('a·b', enable=True), 'a.b')
        self.assertEqual(normalizeforconsole(None, enable=True), '')
    def test_truncatebydispwidth(self):
        self.assertEqual(truncatebydispwidth('abcdef', 5), 'ab...')
        self.assertEqual(truncatebydispwidth('ab', 5), 'ab')
        self.assertEqual(truncatebydispwidth(None, 5), '')
        self.assertEqual(truncatebydispwidth('abcdef', 0), '')
    def test_smarttrunctable_renders_grid(self):
        table = smarttrunctable(['#', 'Song'], [['1', '晴天'], ['2', '夜曲']], term_width=80)
        self.assertIn('晴天', table)
        self.assertIn('Song', table)
    def test_smarttrunctable_rejects_ragged_rows(self):
        with self.assertRaises(ValueError): smarttrunctable(['a', 'b'], [['1']], term_width=80)
    def test_printtable_returns_pretty_table(self):
        table = printtable(['k'], [['v']])
        self.assertEqual(table.rowcount, 1)
    def test_printfullline_prints_repeat_char(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf): printfullline('*', terminal_right_space_len=1)
        line = buf.getvalue().strip('\n')
        self.assertTrue(line)
        self.assertTrue(set(line) <= {'*'})


if __name__ == '__main__':
    unittest.main()
