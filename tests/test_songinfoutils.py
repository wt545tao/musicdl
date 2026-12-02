'''
Function:
    Tests for musicdl.modules.utils.songinfoutils (SongInfoUtils)
Author:
    tunefetch contributors
License:
    PolyForm-Noncommercial-1.0.0 (inherited from musicdl)
'''
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
from musicdl.modules import SongInfo
from musicdl.modules.utils.songinfoutils import SongInfoUtils


'''helpers'''
def make_wav_bytes(num_samples=8000, sample_rate=8000):
    '''build a minimal but valid 16-bit mono PCM wav in memory'''
    data = b'\x00\x00' * num_samples
    wav = b'RIFF' + struct.pack('<I', 36 + len(data)) + b'WAVE'
    wav += b'fmt ' + struct.pack('<IHHIIHH', 16, 1, 1, sample_rate, sample_rate * 2, 2, 16)
    wav += b'data' + struct.pack('<I', len(data))
    return wav + data

def make_image_resp(content, content_type=None):
    resp = Mock()
    resp.headers = {} if content_type is None else {'Content-Type': content_type}
    resp.content = content
    return resp


'''TestPureHelpers'''
class TestPureHelpers(unittest.TestCase):
    def test_normalizetext(self):
        self.assertIsNone(SongInfoUtils.normalizetext(None))
        self.assertIsNone(SongInfoUtils.normalizetext(''))
        self.assertIsNone(SongInfoUtils.normalizetext('   '))
        self.assertIsNone(SongInfoUtils.normalizetext('NULL'))
        self.assertIsNone(SongInfoUtils.normalizetext('null'))
        self.assertIsNone(SongInfoUtils.normalizetext('None'))
        self.assertIsNone(SongInfoUtils.normalizetext('none'))
        self.assertEqual(SongInfoUtils.normalizetext('  x  '), 'x')
        self.assertEqual(SongInfoUtils.normalizetext(123), '123')
    def test_seconds2hms(self):
        self.assertEqual(SongInfoUtils.seconds2hms(3661), '01:01:01')
        self.assertEqual(SongInfoUtils.seconds2hms(0), '-:-:-')
        self.assertEqual(SongInfoUtils.seconds2hms('abc'), '-:-:-')
        self.assertEqual(SongInfoUtils.seconds2hms(None), '-:-:-')
        self.assertEqual(SongInfoUtils.seconds2hms('90.5'), '00:01:30')
    def test_byte2mb(self):
        self.assertEqual(SongInfoUtils.byte2mb(1048576), '1.0 MB')
        self.assertEqual(SongInfoUtils.byte2mb(0), 'NULL')
        self.assertEqual(SongInfoUtils.byte2mb(2048), 'NULL')
        self.assertEqual(SongInfoUtils.byte2mb('abc'), 'NULL')
        self.assertEqual(SongInfoUtils.byte2mb(None), 'NULL')
    def test_mb2byte(self):
        self.assertEqual(SongInfoUtils.mb2byte('NULL'), 0)
        self.assertEqual(SongInfoUtils.mb2byte('1.0 MB'), 1048576)
        self.assertEqual(SongInfoUtils.mb2byte('2MB'), 2097152)
        self.assertEqual(SongInfoUtils.mb2byte(1.5), 1572864)
        self.assertEqual(SongInfoUtils.mb2byte('bad'), 0)
        self.assertEqual(SongInfoUtils.mb2byte(None), 0)
    def test_estimatedurationwithfilesizebr(self):
        self.assertEqual(SongInfoUtils.estimatedurationwithfilesizebr(1048576, 128), '00:01:05')
        self.assertEqual(SongInfoUtils.estimatedurationwithfilesizebr(1048576, 128, return_seconds=True), 65)
        self.assertEqual(SongInfoUtils.estimatedurationwithfilesizebr(0, 128), '-:-:-')
        self.assertEqual(SongInfoUtils.estimatedurationwithfilesizebr(1048576, 0), '-:-:-')
        self.assertEqual(SongInfoUtils.estimatedurationwithfilesizebr(1048576, -1), '-:-:-')
        self.assertEqual(SongInfoUtils.estimatedurationwithfilesizebr(0, 128, return_seconds=True), 0)
    def test_lookslikecoversource(self):
        self.assertTrue(SongInfoUtils.lookslikecoversource('http://cover/u.jpg'))
        self.assertFalse(SongInfoUtils.lookslikecoversource(os.path.join(tempfile.gettempdir(), 'no_such_cover_9x8y7z.png')))
        existing = os.path.join(tempfile.mkdtemp(), 'cover.png')
        with open(existing, 'wb') as fp: fp.write(b'\x89PNG\r\n\x1a\n')
        self.assertTrue(SongInfoUtils.lookslikecoversource(existing))
    def test_naiveguessextfromaudiobytes(self):
        self.assertIsNone(SongInfoUtils.naiveguessextfromaudiobytes(b''))
        self.assertEqual(SongInfoUtils.naiveguessextfromaudiobytes(make_wav_bytes()), 'wav')
    def test_naiveguessdurationfromaudiobytes(self):
        self.assertIsNone(SongInfoUtils.naiveguessdurationfromaudiobytes(b''))
        self.assertAlmostEqual(SongInfoUtils.naiveguessdurationfromaudiobytes(make_wav_bytes()), 1.0, delta=0.1)


'''TestDurationEstimationFromLink'''
class TestDurationEstimationFromLink(unittest.TestCase):
    def test_valid_audio_content(self):
        with patch('musicdl.modules.utils.songinfoutils.requests.get', return_value=make_image_resp(make_wav_bytes(), 'audio/wav')) as mocked_get:
            self.assertEqual(SongInfoUtils.estimatedurationwithfilelink('http://u/a.wav'), 1)
        self.assertEqual(mocked_get.call_args.kwargs.get('timeout'), 10)
    def test_failure_returns_zero(self):
        with patch('musicdl.modules.utils.songinfoutils.requests.get', side_effect=Exception('boom')):
            self.assertEqual(SongInfoUtils.estimatedurationwithfilelink('http://u/a.wav'), 0)
    def test_invalid_content_returns_zero(self):
        with patch('musicdl.modules.utils.songinfoutils.requests.get', return_value=make_image_resp(b'not audio', 'text/html')):
            self.assertEqual(SongInfoUtils.estimatedurationwithfilelink('http://u/a.wav'), 0)


'''TestTextFileHelpers'''
class TestTextFileHelpers(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
    def test_atomicwritetext_roundtrip(self):
        target = Path(self.tmpdir) / 'lyrics.lrc'
        self.assertTrue(SongInfoUtils.atomicwritetext(target, '[00:01.00]hi\n'))
        self.assertEqual(target.read_text(encoding='utf-8'), '[00:01.00]hi\n')
    def test_atomicwritetext_bad_dir_returns_false(self):
        target = Path(self.tmpdir) / 'no_such_subdir' / 'lyrics.lrc'
        self.assertFalse(SongInfoUtils.atomicwritetext(target, 'x\n'))
    def test_maketemppath_same_dir_and_suffix(self):
        audio_path = Path(self.tmpdir) / 'song.wav'
        audio_path.write_bytes(make_wav_bytes())
        temp_path = SongInfoUtils.maketemppath(audio_path)
        self.assertEqual(temp_path.parent, audio_path.parent)
        self.assertEqual(temp_path.suffix, audio_path.suffix)
        self.assertNotEqual(temp_path, audio_path)
    def test_savelrctofile_first_write(self):
        audio_path = Path(self.tmpdir) / 'song.wav'
        audio_path.write_bytes(make_wav_bytes())
        self.assertTrue(SongInfoUtils.savelrctofile(audio_path, '[00:01.00]hi'))
        lrc_path = audio_path.with_suffix('.lrc')
        self.assertEqual(lrc_path.read_text(encoding='utf-8'), '[00:01.00]hi\n')
    def test_savelrctofile_refuses_overwrite_by_default(self):
        audio_path = Path(self.tmpdir) / 'song.wav'
        audio_path.write_bytes(make_wav_bytes())
        self.assertTrue(SongInfoUtils.savelrctofile(audio_path, 'first'))
        self.assertFalse(SongInfoUtils.savelrctofile(audio_path, 'second'))
        self.assertEqual(audio_path.with_suffix('.lrc').read_text(encoding='utf-8'), 'first\n')
    def test_savelrctofile_overwrite_replaces(self):
        audio_path = Path(self.tmpdir) / 'song.wav'
        audio_path.write_bytes(make_wav_bytes())
        self.assertTrue(SongInfoUtils.savelrctofile(audio_path, 'first'))
        self.assertTrue(SongInfoUtils.savelrctofile(audio_path, 'second', overwrite=True))
        self.assertEqual(audio_path.with_suffix('.lrc').read_text(encoding='utf-8'), 'second\n')
    def test_savelrctofile_rejects_empty_and_sentinel(self):
        audio_path = Path(self.tmpdir) / 'song.wav'
        audio_path.write_bytes(make_wav_bytes())
        self.assertFalse(SongInfoUtils.savelrctofile(audio_path, ''))
        self.assertFalse(SongInfoUtils.savelrctofile(audio_path, 'NULL'))
        self.assertFalse(SongInfoUtils.savelrctofile(audio_path, 'None'))
        self.assertFalse(SongInfoUtils.savelrctofile(audio_path, None))
        self.assertFalse(audio_path.with_suffix('.lrc').exists())


'''TestAudioEditingHelpers'''
class TestAudioEditingHelpers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.mkdtemp()
        cls.wav_path = Path(cls.tmpdir) / 'song.wav'
        cls.wav_path.write_bytes(make_wav_bytes())
    def test_audioreadable(self):
        self.assertTrue(SongInfoUtils.audioreadable(self.wav_path))
        self.assertFalse(SongInfoUtils.audioreadable(Path(self.tmpdir) / 'no_such.wav'))
        text_path = Path(self.tmpdir) / 'fake.wav'
        text_path.write_text('this is not audio', encoding='utf-8')
        self.assertFalse(SongInfoUtils.audioreadable(text_path))
        empty_path = Path(self.tmpdir) / 'empty.wav'
        empty_path.write_bytes(b'')
        self.assertFalse(SongInfoUtils.audioreadable(empty_path))
    def test_safeeditaudio_success_with_fake_editor(self):
        self.assertTrue(SongInfoUtils.safeeditaudio(self.wav_path, lambda p, **kw: True))
        self.assertTrue(self.wav_path.exists())
        self.assertTrue(SongInfoUtils.audioreadable(self.wav_path))
        self.assertFalse(list(Path(self.tmpdir).glob('*.bak')))
    def test_safeeditaudio_editor_returning_false(self):
        self.assertFalse(SongInfoUtils.safeeditaudio(self.wav_path, lambda p, **kw: False))
        self.assertTrue(SongInfoUtils.audioreadable(self.wav_path))
    def test_safeeditaudio_editor_raising(self):
        def boom(path, **kw): raise RuntimeError('editor crashed')
        self.assertFalse(SongInfoUtils.safeeditaudio(self.wav_path, boom))
        self.assertTrue(SongInfoUtils.audioreadable(self.wav_path))
    def test_safeeditaudio_missing_file(self):
        self.assertFalse(SongInfoUtils.safeeditaudio(Path(self.tmpdir) / 'no_such.wav', lambda p, **kw: True))
    def test_savelyricsthenwritetagstoaudio_saves_lrc_for_wav(self):
        song = SongInfo(source='NeteaseMusicClient', song_name='song', identifier='w1', ext='wav', work_dir=self.tmpdir, lyric='[00:01.00]hi', cover_url='no_such_cover_9x8y7z.png')
        save_path = song.save_path
        with open(save_path, 'wb') as fp: fp.write(make_wav_bytes())
        results = SongInfoUtils.savelyricsthenwritetagstoaudio(song)
        self.assertTrue(results['lrc_saved'])
        self.assertFalse(results['lyrics_embedded'])
        self.assertFalse(results['basic_tags_embedded'])
        self.assertFalse(results['cover_embedded'])
        lrc_path = Path(save_path).with_suffix('.lrc')
        self.assertTrue(lrc_path.exists())
        self.assertEqual(lrc_path.read_text(encoding='utf-8'), '[00:01.00]hi\n')


'''TestSupplSongInfo'''
class TestSupplSongInfo(unittest.TestCase):
    def test_suppl_updates_meta_from_real_audio(self):
        tmpdir = tempfile.mkdtemp()
        song = SongInfo(source='NeteaseMusicClient', song_name='song', identifier='sup1', ext='wav', work_dir=tmpdir)
        save_path = song.save_path
        with open(save_path, 'wb') as fp: fp.write(make_wav_bytes())
        logger = Mock()
        returned = SongInfoUtils.supplsonginfothensavelyricsthenwritetags(song_info=song, logger_handle=logger, disable_print=True, auto_save_lyrics_then_write_tags=False)
        self.assertIs(returned, song)
        self.assertEqual(song.file_size_bytes, os.path.getsize(save_path))
        self.assertTrue(str(song.file_size).endswith(' MB'))
        self.assertEqual(song.samplerate, 8000)
        self.assertEqual(song.channels, 1)
        self.assertEqual(song.duration_s, 1)
        self.assertEqual(song.duration, '00:00:01')
        logger.warning.assert_not_called()


'''TestLoadImageBytesAndMime'''
class TestLoadImageBytesAndMime(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
    def test_local_png_path(self):
        cover_path = Path(self.tmpdir) / 'cover.png'
        payload = b'\x89PNG\r\n\x1a\n' + b'rest-of-image'
        cover_path.write_bytes(payload)
        data, mime = SongInfoUtils.loadimagebytesandmime(str(cover_path))
        self.assertEqual(data, payload)
        self.assertEqual(mime, 'image/png')
    def test_empty_cover_raises(self):
        with self.assertRaises(ValueError): SongInfoUtils.loadimagebytesandmime('   ')
    def test_url_jpeg_content_type(self):
        payload = b'\xFF\xD8\xFF\xe0' + b'jpeg-data'
        with patch('musicdl.modules.utils.songinfoutils.requests.get', return_value=make_image_resp(payload, 'image/jpeg; charset=utf-8')) as mocked_get:
            data, mime = SongInfoUtils.loadimagebytesandmime('http://u/cover.jpg', timeout=7)
        self.assertEqual(data, payload)
        self.assertEqual(mime, 'image/jpeg')
        self.assertEqual(mocked_get.call_args.kwargs.get('timeout'), 7)
    def test_url_signature_fallback_to_png(self):
        payload = b'\x89PNG\r\n\x1a\n' + b'png-data'
        with patch('musicdl.modules.utils.songinfoutils.requests.get', return_value=make_image_resp(payload, None)):
            _, mime = SongInfoUtils.loadimagebytesandmime('http://u/cover')
        self.assertEqual(mime, 'image/png')
    def test_url_non_image_content_type_raises(self):
        with patch('musicdl.modules.utils.songinfoutils.requests.get', return_value=make_image_resp(b'<html></html>', 'text/html')):
            with self.assertRaises(ValueError): SongInfoUtils.loadimagebytesandmime('http://u/page')
    def test_url_http_error_propagates(self):
        bad_resp = make_image_resp(b'', 'text/html')
        bad_resp.raise_for_status = Mock(side_effect=Exception('404'))
        with patch('musicdl.modules.utils.songinfoutils.requests.get', return_value=bad_resp):
            with self.assertRaises(Exception): SongInfoUtils.loadimagebytesandmime('http://u/missing.jpg')


if __name__ == '__main__':
    unittest.main()
