'''
Function:
    Tests for HLS downloader (musicdl.modules.utils.hls)
Author:
    tunefetch contributors
License:
    PolyForm-Noncommercial-1.0.0 (inherited from musicdl)
'''
import os
import shutil
import base64
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
import m3u8
from musicdl.modules.utils.hls import HLSDownloader, KeySpec, MapSpec, SegmentSpec, VariantInfo, DownloadReport
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.backends import default_backend


'''helpers'''
def _makevariant(index, bandwidth, average_bandwidth=None, codecs=None):
    return VariantInfo(index=index, uri=f'v{index}.m3u8', absolute_uri=f'http://x/v{index}.m3u8', bandwidth=bandwidth, average_bandwidth=average_bandwidth, resolution=None, codecs=codecs, frame_rate=None)

def _makesegment(index=0, uri='http://x/seg.ts', byterange=None, key=None, init_map=None, media_sequence=0):
    return SegmentSpec(index=index, uri=uri, byterange=byterange, key=key, init_map=init_map, media_sequence=media_sequence)

class _StubTask:
    def __init__(self): self.completed = 0

class _StubProgress:
    def __init__(self): self.tasks = [_StubTask()]
    def update(self, task_id, **kwargs): pass
    def advance(self, task_id, n=1): self.tasks[task_id].completed += n

def _aes_cbc_encrypt(key, iv, plaintext):
    encryptor = Cipher(algorithms.AES(key), modes.CBC(iv), backend=default_backend()).encryptor()
    return encryptor.update(plaintext) + encryptor.finalize()

def _downloader(tmpdir, **kwargs):
    kwargs.setdefault('output_dir', tmpdir)
    kwargs.setdefault('disable_print', True)
    downloader = HLSDownloader(**kwargs)
    downloader.ffmpeg_path = None
    return downloader


'''TestSelectVariant'''
class TestSelectVariant(unittest.TestCase):
    def setUp(self):
        self.variants = [_makevariant(0, 500000), _makevariant(1, 2000000, average_bandwidth=1800000)]
    def _dl(self):
        return _downloader(tempfile.mkdtemp())
    def test_empty_raises(self):
        with self.assertRaises(ValueError):
            self._dl().selectvariant([], 'best')
    def test_best_and_lowest(self):
        self.assertEqual(self._dl().selectvariant(self.variants, 'best').index, 1)
        self.assertEqual(self._dl().selectvariant(self.variants, 'lowest').index, 0)
    def test_numeric_string_nearest(self):
        self.assertEqual(self._dl().selectvariant(self.variants, '900000').index, 0)
        self.assertEqual(self._dl().selectvariant(self.variants, '1500000').index, 1)
    def test_string_with_digits_uses_embedded_number(self):
        self.assertEqual(self._dl().selectvariant(self.variants, '~900kbps~').index, 0)
    def test_nondigit_string_falls_back_to_best(self):
        self.assertEqual(self._dl().selectvariant(self.variants, 'hi-fi').index, 1)
    def test_int_quality_nearest(self):
        self.assertEqual(self._dl().selectvariant(self.variants, 900000).index, 0)
    def test_callable_index_clamped(self):
        self.assertEqual(self._dl().selectvariant(self.variants, lambda vs: 10).index, 1)
        self.assertEqual(self._dl().selectvariant(self.variants, lambda vs: -5).index, 0)
        self.assertEqual(self._dl().selectvariant(self.variants, lambda vs: 1).index, 1)
    def test_average_bandwidth_preferred(self):
        self.assertEqual(self._dl().selectvariant([_makevariant(0, 500000, average_bandwidth=100), _makevariant(1, 500000, average_bandwidth=200)], 'best').index, 1)


'''TestByterangeParsing'''
class TestByterangeParsing(unittest.TestCase):
    def setUp(self):
        self.dl = _downloader(tempfile.mkdtemp())
    def test_parsebyterange(self):
        self.assertEqual(self.dl.parsebyterange('1000@500'), (1000, 500))
        self.assertEqual(self.dl.parsebyterange(' 7@0 '), (7, 0))
    def test_parsebyterange_missing_offset_raises(self):
        with self.assertRaises(ValueError):
            self.dl.parsebyterange('1000')
    def test_resolvebyterange_explicit_offset(self):
        cursor = {}
        self.assertEqual(self.dl.resolvebyterange('u', '100@200', cursor), '100@200')
        self.assertEqual(cursor, {'u': 300})
    def test_resolvebyterange_implicit_offset_tracks_cursor(self):
        cursor = {}
        self.assertEqual(self.dl.resolvebyterange('u', '50', cursor), '50@0')
        self.assertEqual(self.dl.resolvebyterange('u', '60', cursor), '60@50')
        self.assertEqual(cursor, {'u': 110})
    def test_resolvebyterange_none_or_empty(self):
        cursor = {}
        self.assertIsNone(self.dl.resolvebyterange('u', None, cursor))
        self.assertIsNone(self.dl.resolvebyterange('u', '  ', cursor))
        self.assertEqual(cursor, {})


'''TestEncryptionHelpers'''
class TestEncryptionHelpers(unittest.TestCase):
    def setUp(self):
        self.dl = _downloader(tempfile.mkdtemp())
    def test_classifyencryptionmethod(self):
        classify = self.dl.classifyencryptionmethod
        for method in ('AES-128', 'aes_128_cbc', 'AES-CBC', 'cbc'):
            self.assertEqual(classify(method), 'CBC')
        for method in ('AES-CTR', 'AES-128-CTR', 'AES-256-CTR'):
            self.assertEqual(classify(method), 'CTR')
        for method in ('SAMPLE-AES', 'SAMPLE-AES-CTR', 'skd'):
            self.assertEqual(classify(method), 'DRM')
        self.assertEqual(classify('FOO'), 'UNSUPPORTED')
        self.assertEqual(classify(''), 'UNSUPPORTED')
    def test_decodekeyguess_passthrough_with_nul(self):
        self.assertEqual(self.dl.decodekeyguess(b'\x00\x01\x02'), b'\x00\x01\x02')
    def test_decodekeyguess_hex(self):
        self.assertEqual(self.dl.decodekeyguess(b'0x' + b'ab' * 16), bytes.fromhex('ab' * 16))
        self.assertEqual(self.dl.decodekeyguess(b'AB' * 24), bytes.fromhex('AB' * 24))
        self.assertEqual(self.dl.decodekeyguess(b'cd' * 32), bytes.fromhex('cd' * 32))
    def test_decodekeyguess_base64(self):
        raw = base64.b64encode(b'K' * 16)
        self.assertEqual(self.dl.decodekeyguess(raw), b'K' * 16)
    def test_decodekeyguess_falls_back_to_raw(self):
        self.assertEqual(self.dl.decodekeyguess(b'shortkey'), b'shortkey')
    def test_expectedkeylength(self):
        self.assertEqual(self.dl.expectedkeylength('AES-256-CTR'), 32)
        self.assertEqual(self.dl.expectedkeylength('AES-192'), 24)
        self.assertEqual(self.dl.expectedkeylength('AES-128'), 16)
        self.assertEqual(self.dl.expectedkeylength(''), 16)
    def test_prepareaeskey_exact(self):
        self.assertEqual(self.dl.prepareaeskey('AES-128', b'K' * 16), b'K' * 16)
    def test_prepareaeskey_truncates_long(self):
        self.assertEqual(self.dl.prepareaeskey('AES-128', b'!' * 32), b'!' * 16)
    def test_prepareaeskey_pads_short(self):
        self.assertEqual(self.dl.prepareaeskey('AES-128', b'K' * 8), b'K' * 8 + b'\x00' * 8)
    def test_prepareaeskey_strict_raises(self):
        dl = _downloader(tempfile.mkdtemp(), strict_key_length=True)
        with self.assertRaises(ValueError):
            dl.prepareaeskey('AES-128', b'K' * 8)
    def test_deriveiv_from_sequence_number(self):
        self.assertEqual(self.dl.deriveiv(None, 0), b'\x00' * 16)
        self.assertEqual(self.dl.deriveiv(None, 1), b'\x00' * 15 + b'\x01')
    def test_deriveiv_from_hex(self):
        self.assertEqual(self.dl.deriveiv('0x' + 'ab' * 16, 0), bytes.fromhex('ab' * 16))
        self.assertEqual(self.dl.deriveiv('0102', 0), b'\x00' * 14 + b'\x01\x02')
    def test_deriveiv_from_text(self):
        self.assertEqual(self.dl.deriveiv('abc', 0), b'\x00' * 13 + b'abc')
    def test_mayberemovepkcs7padding(self):
        self.assertEqual(self.dl.mayberemovepkcs7padding(b'abc' + b'\x03' * 3), b'abc')
        self.assertEqual(self.dl.mayberemovepkcs7padding(b'abc\x00'), b'abc\x00')
        self.assertEqual(self.dl.mayberemovepkcs7padding(b'abc\x05'), b'abc\x05')
        self.assertEqual(self.dl.mayberemovepkcs7padding(b''), b'')
    def test_decryptwholesegment_modes(self):
        key, iv = b'K' * 16, b'I' * 16
        encryptor = Cipher(algorithms.AES(key), modes.CBC(iv), backend=default_backend()).encryptor()
        ciphertext = encryptor.update(b'A' * 16) + encryptor.finalize()
        self.assertEqual(self.dl.decryptwholesegment(ciphertext, 'CBC', key, iv), b'A' * 16)
        ctr = self.dl.aesctrcrypt(b'DATA', key, iv)
        self.assertEqual(self.dl.decryptwholesegment(ctr, 'CTR', key, iv), b'DATA')
        with self.assertRaises(NotImplementedError):
            self.dl.decryptwholesegment(ciphertext, 'GCM', key, iv)
    def test_aescbcdecrypt_rejects_bad_length(self):
        with self.assertRaises(ValueError):
            self.dl.aescbcdecrypt(b'short', b'K' * 16, b'I' * 16)


'''TestExtensionGuessing'''
class TestExtensionGuessing(unittest.TestCase):
    def setUp(self):
        self.dl = _downloader(tempfile.mkdtemp())
    def test_builddestinationpath_with_requested(self):
        self.assertEqual(self.dl.builddestinationpath('C:/out/song.mp3', 'merged.mp3', '.m4a'), 'C:\\out\\song.mp3' if os.name == 'nt' else 'C:/out/song.mp3')
        self.assertTrue(self.dl.builddestinationpath('C:/out/song', 'merged.mp3', '.m4a').endswith('song.m4a'))
    def test_builddestinationpath_from_merged(self):
        dest = self.dl.builddestinationpath(None, os.path.join('tmp', 'merged.mp3'), '.m4a')
        self.assertTrue(dest.endswith('merged.m4a'))
    def test_guesssourceextension_init_map(self):
        segs = [_makesegment(init_map=MapSpec('http://x/init.mp4', None))]
        self.assertEqual(self.dl.guesssourceextension(segs, None), '.mp4')
        self.assertEqual(self.dl.guesssourceextension(segs, _makevariant(0, 1, codecs='mp4a.40.2')), '.m4a')
    def test_guesssourceextension_from_uris(self):
        self.assertEqual(self.dl.guesssourceextension([_makesegment(uri='http://x/a.aac')], None), '.aac')
        self.assertEqual(self.dl.guesssourceextension([_makesegment(uri='http://x/a.mp3')], None), '.mp3')
        self.assertEqual(self.dl.guesssourceextension([_makesegment(uri='http://x/a.ts')], None), '.ts')
    def test_guesssourceextension_from_codecs(self):
        self.assertEqual(self.dl.guesssourceextension([_makesegment(uri='http://x/a')], _makevariant(0, 1, codecs='mp4a.40.2')), '.m4a')
        self.assertEqual(self.dl.guesssourceextension([_makesegment(uri='http://x/a')], _makevariant(0, 1, codecs='mp3')), '.mp3')
        self.assertEqual(self.dl.guesssourceextension([_makesegment(uri='http://x/a')], None), '.bin')
    def test_guesstargetextension_explicit_format(self):
        self.assertEqual(self.dl.guesstargetextension([], None, 'MP3'), '.mp3')
        self.assertEqual(self.dl.guesstargetextension([], None, '.flac'), '.flac')
    def test_guesstargetextension_auto_from_codecs(self):
        for codecs, expected in (('mp4a.40.2', '.m4a'), ('mp3', '.mp3'), ('opus', '.opus'), ('vorbis', '.ogg')):
            self.assertEqual(self.dl.guesstargetextension([], _makevariant(0, 1, codecs=codecs), 'auto'), expected)


'''TestKeysAndMaps'''
class TestKeysAndMaps(unittest.TestCase):
    def setUp(self):
        self.dl = _downloader(tempfile.mkdtemp())
    def test_tokeyspec_resolves_relative_uri(self):
        playlist = m3u8.loads('#EXTM3U\n#EXT-X-TARGETDURATION:6\n#EXTINF:5.0,\nseg.ts\n#EXT-X-ENDLIST', uri='http://base/path/index.m3u8')
        key_obj = MagicMock(uri='keys/key1.bin', method='AES-128', iv='0xAB', keyformat=None)
        spec = self.dl.tokeyspec(playlist, key_obj)
        self.assertEqual(spec.uri, 'http://base/path/keys/key1.bin')
        self.assertEqual(spec.method, 'AES-128')
        self.assertEqual(spec.iv, '0xAB')
    def test_tokeyspec_data_and_skd_untouched(self):
        playlist = m3u8.loads('#EXTM3U\n#EXT-X-TARGETDURATION:6\n#EXTINF:5.0,\nseg.ts\n#EXT-X-ENDLIST', uri='http://base/index.m3u8')
        for uri in ('data:text/plain;base64,AAAA', 'skd://key65'):
            spec = self.dl.tokeyspec(playlist, MagicMock(uri=uri, method='AES-128', iv=None, keyformat=None))
            self.assertEqual(spec.uri, uri)
        self.assertIsNone(self.dl.tokeyspec(playlist, None))
    def test_tomapspec(self):
        playlist = m3u8.loads('#EXTM3U\n#EXT-X-TARGETDURATION:6\n#EXTINF:5.0,\nseg.ts\n#EXT-X-ENDLIST', uri='http://base/path/index.m3u8')
        self.assertIsNone(self.dl.tomapspec(playlist, None))
        spec = self.dl.tomapspec(playlist, MagicMock(absolute_uri=None, uri='init.mp4', byterange='100@0'))
        self.assertEqual(spec.uri, 'http://base/path/init.mp4')
        self.assertEqual(spec.byterange, '100@0')
        spec = self.dl.tomapspec(playlist, MagicMock(absolute_uri='http://abs/init.mp4', uri='ignored', byterange=None))
        self.assertEqual(spec.uri, 'http://abs/init.mp4')
        self.assertIsNone(self.dl.tomapspec(playlist, MagicMock(absolute_uri=None, uri=None, byterange=None)))
    def test_buildsegmentplan_key_and_map_and_sequence(self):
        text = ('#EXTM3U\n#EXT-X-TARGETDURATION:6\n#EXT-X-MEDIA-SEQUENCE:5\n'
                '#EXT-X-MAP:URI="init.mp4"\n'
                '#EXT-X-KEY:METHOD=AES-128,URI="keys/key1.bin",IV=0x9c7db8778570d05c3177c349fd9236aa\n'
                '#EXTINF:5.0,\nseg0.ts\n#EXTINF:5.0,\nseg1.ts\n#EXT-X-ENDLIST')
        playlist = m3u8.loads(text, uri='http://base/path/index.m3u8')
        segments = self.dl.buildsegmentplan(playlist)
        self.assertEqual([s.index for s in segments], [0, 1])
        self.assertEqual([s.media_sequence for s in segments], [5, 5])
        for seg in segments:
            self.assertEqual(seg.init_map.uri, 'http://base/path/init.mp4')
            self.assertEqual(seg.key.method, 'AES-128')
            self.assertEqual(seg.key.uri, 'http://base/path/keys/key1.bin')
            self.assertEqual(seg.key.iv, '0x9c7db8778570d05c3177c349fd9236aa')
    def test_buildsegmentplan_empty_playlist(self):
        playlist = m3u8.loads('#EXTM3U\n#EXT-X-TARGETDURATION:6\n#EXT-X-ENDLIST', uri='http://base/index.m3u8')
        self.assertEqual(self.dl.buildsegmentplan(playlist), [])


'''TestFetching'''
class TestFetching(unittest.TestCase):
    def setUp(self):
        self.dl = _downloader(tempfile.mkdtemp())
    def test_getkeybytes_data_base64(self):
        uri = 'data:text/plain;base64,' + base64.b64encode(b'KEYKEYKEYKEYKEY1').decode()
        self.assertEqual(self.dl.getkeybytes(uri), b'KEYKEYKEYKEYKEY1')
    def test_getkeybytes_data_plain(self):
        self.assertEqual(self.dl.getkeybytes('data:text/plain,hello'), b'hello')
    def test_getkeybytes_unsupported_data_raises(self):
        with self.assertRaises(ValueError):
            self.dl.getkeybytes('data:noseparator')
    def test_getkeybytes_skd_raises(self):
        with self.assertRaises(NotImplementedError):
            self.dl.getkeybytes('skd://key65')
    def test_getkeybytes_network_cached(self):
        with patch.object(self.dl, 'fetchbytes', return_value=b'NETKEY') as mocked:
            self.assertEqual(self.dl.getkeybytes('http://x/key.bin'), b'NETKEY')
            self.assertEqual(self.dl.getkeybytes('http://x/key.bin'), b'NETKEY')
        self.assertEqual(mocked.call_count, 1)
    def test_getmapbytes_cached(self):
        spec = MapSpec('http://x/init.mp4', None)
        with patch.object(self.dl, 'fetchbytes', return_value=b'INITDATA') as mocked:
            self.assertEqual(self.dl.getmapbytes(spec), b'INITDATA')
            self.assertEqual(self.dl.getmapbytes(spec), b'INITDATA')
        self.assertEqual(mocked.call_count, 1)
    def test_getsession_reuses_and_merges(self):
        dl = _downloader(tempfile.mkdtemp(), headers={'user-agent': 'ua'}, cookies={'sid': '1'})
        session = dl.getsession()
        self.assertEqual(session.headers.get('user-agent'), 'ua')
        self.assertEqual(session.cookies.get('sid'), '1')
        self.assertIs(dl.getsession(), session)
    def test_request_retries_then_succeeds(self):
        dl = _downloader(tempfile.mkdtemp(), max_retries=3)
        resp_ok = MagicMock()
        session = MagicMock()
        session.request.side_effect = [RuntimeError('e1'), RuntimeError('e2'), resp_ok]
        with patch.object(dl, 'getsession', return_value=session), patch('musicdl.modules.utils.hls.time.sleep'):
            self.assertIs(dl.request('http://x'), resp_ok)
        self.assertEqual(session.request.call_count, 3)
    def test_request_all_fail_raises(self):
        dl = _downloader(tempfile.mkdtemp(), max_retries=2)
        session = MagicMock()
        session.request.side_effect = RuntimeError('down')
        with patch.object(dl, 'getsession', return_value=session), patch('musicdl.modules.utils.hls.time.sleep'):
            with self.assertRaises(RuntimeError):
                dl.request('http://x')
        self.assertEqual(session.request.call_count, 2)
    def test_gettext_and_fetchbytes(self):
        resp = MagicMock()
        resp.text = 'PLAYLIST'
        with patch.object(self.dl, 'request', return_value=resp) as mocked:
            self.assertEqual(self.dl.gettext('http://x'), 'PLAYLIST')
            resp.close.assert_called_once()
            mocked.assert_called_with('http://x', stream=False)
        resp = MagicMock()
        resp.iter_content.return_value = [b'aa', b'', b'bb']
        with patch.object(self.dl, 'request', return_value=resp) as mocked:
            self.assertEqual(self.dl.fetchbytes('http://x/data', '100@200'), b'aabb')
            self.assertEqual(mocked.call_args.kwargs['headers'], {'Range': 'bytes=200-299'})
            self.assertEqual(mocked.call_args.kwargs['stream'], True)
        resp = MagicMock()
        resp.iter_content.return_value = [b'xyz']
        with patch.object(self.dl, 'request', return_value=resp) as mocked:
            self.assertEqual(self.dl.fetchbytes('http://x/data', None), b'xyz')
            self.assertEqual(mocked.call_args.kwargs['headers'], {})


'''TestSegmentFetchAndDecrypt'''
class TestSegmentFetchAndDecrypt(unittest.TestCase):
    def setUp(self):
        self.dl = _downloader(tempfile.mkdtemp())
    def test_payload_plain_passthrough(self):
        spec = _makesegment(uri='http://x/seg.ts', byterange='10@0')
        with patch.object(self.dl, 'fetchbytes', return_value=b'RAW') as mocked:
            self.assertEqual(self.dl.downloadsegmentpayload(spec), b'RAW')
            mocked.assert_called_once_with('http://x/seg.ts', '10@0')
    def test_payload_method_none_passthrough(self):
        spec = _makesegment(key=KeySpec('NONE', None, None, None))
        with patch.object(self.dl, 'fetchbytes', return_value=b'RAW') as mocked:
            self.assertEqual(self.dl.downloadsegmentpayload(spec), b'RAW')
            mocked.assert_called_once_with(spec.uri, None)
    def test_fetchencrypted_drm_raises(self):
        spec = _makesegment(key=KeySpec('SAMPLE-AES', 'skd://k', None, None))
        with self.assertRaises(NotImplementedError):
            self.dl.fetchencryptedorplainsegment(spec)
    def test_fetchencrypted_cbc_aligns_range(self):
        spec = _makesegment(byterange='30@20', key=KeySpec('AES-128', 'http://x/key', None, None))
        with patch.object(self.dl, 'fetchbytes', return_value=b'CIPHER') as mocked:
            self.assertEqual(self.dl.fetchencryptedorplainsegment(spec), b'CIPHER')
            mocked.assert_called_once_with(spec.uri, '64@0')
    def test_fetchencrypted_ctr_aligns_range(self):
        spec = _makesegment(byterange='30@20', key=KeySpec('AES-128-CTR', 'http://x/key', None, None))
        with patch.object(self.dl, 'fetchbytes', return_value=b'CIPHER') as mocked:
            self.assertEqual(self.dl.fetchencryptedorplainsegment(spec), b'CIPHER')
            mocked.assert_called_once_with(spec.uri, '48@16')
    def test_decryptsegment_rejects_drm_keyformat(self):
        spec = _makesegment(key=KeySpec('AES-128', 'http://x/key', None, 'fairplay'))
        with self.assertRaises(NotImplementedError):
            self.dl.decryptsegment(spec, b'data')
    def test_decryptsegment_missing_key_uri_raises(self):
        spec = _makesegment(key=KeySpec('AES-128', None, None, None))
        with self.assertRaises(RuntimeError):
            self.dl.decryptsegment(spec, b'data')
    def test_decryptsegment_cbc_whole_segment(self):
        key, iv_hex = b'A' * 16, '0x' + '00' * 15 + '01'
        iv = bytes.fromhex('00' * 15 + '01')
        ciphertext = _aes_cbc_encrypt(key, iv, b'hello' + b'\x0b' * 11)
        spec = _makesegment(key=KeySpec('AES-128', 'http://x/key', iv_hex, None))
        with patch.object(self.dl, 'getkeybytes', return_value=key):
            self.assertEqual(self.dl.decryptsegment(spec, ciphertext), b'hello')
    def test_downloadsegmentpayload_aes_endtoend(self):
        key, iv_hex = b'A' * 16, '0x' + '00' * 15 + '01'
        iv = bytes.fromhex('00' * 15 + '01')
        ciphertext = _aes_cbc_encrypt(key, iv, b'payload-data' + b'\x04' * 4)
        spec = _makesegment(key=KeySpec('AES-128', 'http://x/key', iv_hex, None))
        with patch.object(self.dl, 'fetchbytes', return_value=ciphertext), patch.object(self.dl, 'getkeybytes', return_value=key):
            self.assertEqual(self.dl.downloadsegmentpayload(spec), b'payload-data')


'''TestIOAndSegments'''
class TestIOAndSegments(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.dl = _downloader(self.tmpdir)
    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)
    def test_atomicwrite_creates_dirs_and_content(self):
        path = os.path.join(self.tmpdir, 'nested', 'dir', 'seg.bin')
        self.dl.atomicwrite(path, b'DATA')
        with open(path, 'rb') as fp:
            self.assertEqual(fp.read(), b'DATA')
    def test_downloadsegments_writes_files_in_order(self):
        segs = [_makesegment(index=i, uri=f'http://x/s{i}') for i in range(3)]
        with patch.object(self.dl, 'downloadsegmentpayload', side_effect=lambda spec: f'P{spec.index}'.encode()):
            paths = self.dl.downloadsegments(segs, os.path.join(self.tmpdir, 'segs'), _StubProgress(), 0)
        self.assertEqual([os.path.basename(p) for p in paths], ['seg_000000.bin', 'seg_000001.bin', 'seg_000002.bin'])
        with open(paths[1], 'rb') as fp:
            self.assertEqual(fp.read(), b'P1')
    def test_downloadsegments_skips_existing_files(self):
        segs = [_makesegment(index=0, uri='http://x/s0')]
        segdir = os.path.join(self.tmpdir, 'segs')
        os.makedirs(segdir)
        existing = os.path.join(segdir, 'seg_000000.bin')
        with open(existing, 'wb') as fp:
            fp.write(b'EXISTING')
        with patch.object(self.dl, 'downloadsegmentpayload', side_effect=AssertionError('should not be called')) as mocked:
            paths = self.dl.downloadsegments(segs, segdir, _StubProgress(), 0)
        mocked.assert_not_called()
        self.assertEqual(paths, [existing])
    def test_downloadsegments_aggregates_errors(self):
        segs = [_makesegment(index=i, uri=f'http://x/s{i}') for i in range(2)]
        def boom(spec):
            raise RuntimeError('net fail')
        with patch.object(self.dl, 'downloadsegmentpayload', side_effect=boom):
            with self.assertRaises(RuntimeError):
                self.dl.downloadsegments(segs, os.path.join(self.tmpdir, 'segs'), _StubProgress(), 0)
    def test_mergesegments_writes_map_once_then_payloads(self):
        segdir = os.path.join(self.tmpdir, 'segs')
        os.makedirs(segdir)
        for i, data in enumerate((b'AAA', b'BBB')):
            with open(os.path.join(segdir, f'seg_{i:06d}.bin'), 'wb') as fp:
                fp.write(data)
        init_map = MapSpec('http://x/init.mp4', None)
        segs = [_makesegment(index=0, init_map=init_map), _makesegment(index=1, init_map=init_map)]
        merged = os.path.join(self.tmpdir, 'merged.bin')
        with patch.object(self.dl, 'getmapbytes', return_value=b'MAP') as mocked:
            self.dl.mergesegments(segs, [os.path.join(segdir, 'seg_000000.bin'), os.path.join(segdir, 'seg_000001.bin')], merged)
        self.assertEqual(mocked.call_count, 1)
        with open(merged, 'rb') as fp:
            self.assertEqual(fp.read(), b'MAPAAABBB')
    def test_finalizeoutput_without_ffmpeg_copies(self):
        merged = os.path.join(self.tmpdir, 'merged.mp3')
        with open(merged, 'wb') as fp:
            fp.write(b'MERGED')
        dest, used_ffmpeg, ext = self.dl.finalizeoutput(merged, [_makesegment(uri='http://x/a.mp3')], None, os.path.join(self.tmpdir, 'out.mp3'), 'auto', True)
        self.assertFalse(used_ffmpeg)
        self.assertEqual(ext, '.mp3')
        with open(dest, 'rb') as fp:
            self.assertEqual(fp.read(), b'MERGED')
    def test_finalizeoutput_ffmpeg_failure_falls_back(self):
        merged = os.path.join(self.tmpdir, 'merged.mp3')
        with open(merged, 'wb') as fp:
            fp.write(b'MERGED')
        self.dl.ffmpeg_path = 'ffmpeg'
        with patch.object(self.dl, 'ffmpegcopyaudio', side_effect=RuntimeError('boom')):
            dest, used_ffmpeg, ext = self.dl.finalizeoutput(merged, [_makesegment(uri='http://x/a.mp3')], None, os.path.join(self.tmpdir, 'out.mp3'), 'auto', True)
        self.assertFalse(used_ffmpeg)
        self.assertTrue(os.path.exists(dest))
    def test_finalizeoutput_ffmpeg_success(self):
        merged = os.path.join(self.tmpdir, 'merged.mp3')
        with open(merged, 'wb') as fp:
            fp.write(b'MERGED')
        output_path = os.path.join(self.tmpdir, 'out.m4a')
        self.dl.ffmpeg_path = 'ffmpeg'
        with patch.object(self.dl, 'ffmpegcopyaudio', return_value=None):
            dest, used_ffmpeg, ext = self.dl.finalizeoutput(merged, [_makesegment(uri='http://x/a.ts')], None, output_path, 'auto', True)
        self.assertTrue(used_ffmpeg)
        self.assertEqual((dest, ext), (output_path, '.ts'))
    def test_ffmpegcopyaudio_success_and_failure(self):
        output_path = os.path.join(self.tmpdir, 'out.m4a')
        with open(output_path, 'wb') as fp:
            fp.write(b'x')
        with patch('musicdl.modules.utils.hls.subprocess.run', return_value=MagicMock(returncode=0, stderr='')) as mocked:
            self.dl.ffmpeg_path = 'ffx'
            self.dl.ffmpegcopyaudio('in.mp3', output_path)
            self.assertEqual(mocked.call_args.args[0][0], 'ffx')
        with patch('musicdl.modules.utils.hls.subprocess.run', return_value=MagicMock(returncode=1, stderr='boom')):
            with self.assertRaises(RuntimeError):
                self.dl.ffmpegcopyaudio('in.mp3', os.path.join(self.tmpdir, 'out2.m4a'))


'''TestDownloadEndToEnd'''
class TestDownloadEndToEnd(unittest.TestCase):
    MEDIA = ('#EXTM3U\n#EXT-X-TARGETDURATION:6\n#EXT-X-MEDIA-SEQUENCE:0\n'
             '#EXTINF:5.0,\nseg0.mp3\n#EXTINF:5.0,\nseg1.mp3\n#EXT-X-ENDLIST')
    MASTER = ('#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=500000,CODECS="mp4a.40.2"\nlow.m3u8\n'
              '#EXT-X-STREAM-INF:BANDWIDTH=2000000,CODECS="mp4a.40.2"\nhigh.m3u8\n')
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.dl = _downloader(self.tmpdir)
    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)
    def test_download_media_playlist_direct(self):
        with patch.object(self.dl, 'gettext', return_value=self.MEDIA) as mocked_text, patch.object(self.dl, 'fetchbytes', side_effect=lambda uri, br: {'http://live/seg0.mp3': b'P0', 'http://live/seg1.mp3': b'P1'}[uri]):
            report = self.dl.download('http://live/index.m3u8', output_path=os.path.join(self.tmpdir, 'song.mp3'), progress=_StubProgress(), progress_id=0)
        mocked_text.assert_called_once_with('http://live/index.m3u8')
        self.assertIsInstance(report, DownloadReport)
        self.assertEqual(report.segment_count, 2)
        self.assertEqual(report.used_ffmpeg, False)
        self.assertEqual(report.final_extension, '.mp3')
        self.assertEqual(report.source_extension, '.mp3')
        self.assertEqual(report.media_playlist_url, 'http://live/index.m3u8')
        self.assertEqual(report.temp_dir, '')
        self.assertEqual(report.selected_variant, None)
        with open(report.final_path, 'rb') as fp:
            self.assertEqual(fp.read(), b'P0P1')
        self.assertFalse(os.path.exists(report.merged_path))
    def test_download_keep_temp_preserves_files(self):
        with patch.object(self.dl, 'gettext', return_value=self.MEDIA), patch.object(self.dl, 'fetchbytes', side_effect=lambda uri, br: b'X'):
            report = self.dl.download('http://live/index.m3u8', output_path=os.path.join(self.tmpdir, 'song.mp3'), keep_temp=True, progress=_StubProgress(), progress_id=0)
        self.assertTrue(os.path.isdir(report.temp_dir))
        self.assertTrue(os.path.exists(report.merged_path))
        with open(report.final_path, 'rb') as fp:
            self.assertEqual(fp.read(), b'XX')
    def test_download_via_master_selects_best_variant(self):
        media_url = 'http://live/high.m3u8'
        with patch.object(self.dl, 'gettext', side_effect=[self.MASTER, self.MEDIA]) as mocked_text, patch.object(self.dl, 'fetchbytes', side_effect=lambda uri, br: b'SEG'):
            report = self.dl.download('http://live/master.m3u8', output_path=os.path.join(self.tmpdir, 'song.m4a'), quality='best', progress=_StubProgress(), progress_id=0)
        self.assertEqual(mocked_text.call_args_list[1], ((media_url,),))
        self.assertEqual(report.selected_variant.bandwidth, 2000000)
        self.assertEqual(report.media_playlist_url, media_url)
        self.assertEqual(report.segment_count, 2)
        with open(report.final_path, 'rb') as fp:
            self.assertEqual(fp.read(), b'SEGSEG')
    def test_download_resolves_audio_rendition_group(self):
        media_group = ('#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-TARGETDURATION:6\n'
                       '#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="aud",NAME="en",DEFAULT=YES,URI="audio/en.m3u8"\n')
        audio_playlist = ('#EXTM3U\n#EXT-X-TARGETDURATION:6\n#EXTINF:5.0,\nseg0.aac\n#EXT-X-ENDLIST')
        with patch.object(self.dl, 'gettext', side_effect=[media_group, audio_playlist]) as mocked_text, patch.object(self.dl, 'fetchbytes', side_effect=lambda uri, br: b'AUD'):
            report = self.dl.download('http://live/master.m3u8', output_path=os.path.join(self.tmpdir, 'song.m4a'), progress=_StubProgress(), progress_id=0)
        self.assertEqual(mocked_text.call_args_list[1], (('http://live/audio/en.m3u8',),))
        self.assertEqual(report.selected_variant, None)
        with open(report.final_path, 'rb') as fp:
            self.assertEqual(fp.read(), b'AUD')
    def test_download_empty_media_playlist_raises(self):
        empty = '#EXTM3U\n#EXT-X-TARGETDURATION:6\n#EXT-X-ENDLIST'
        with patch.object(self.dl, 'gettext', return_value=empty):
            with self.assertRaises(ValueError):
                self.dl.download('http://live/index.m3u8', progress=_StubProgress(), progress_id=0)


if __name__ == '__main__':
    unittest.main()
