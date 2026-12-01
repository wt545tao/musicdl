'''
Function:
    Tests for the audio-quality assessment module (musicdl.modules.utils.quality)
Author:
    tunefetch contributors
License:
    PolyForm-Noncommercial-1.0.0 (inherited from musicdl)
'''
import unittest
from musicdl.modules import SongInfo
from musicdl.modules.utils.quality import (
    estimatebitratekbps, assessquality, qualityscore, normalizeidentity, songidentity,
    besttrack, pickbesttracks, filterbyquality, formatqualitylabel, stripprefix, stripsuffix,
    LOSSLESS_EXTENSIONS, QUALITY_LEVEL_RANKS, QUALITY_FILTER_RANKS,
)


'''makersonginfo'''
def makersonginfo(ext=None, file_size_bytes=None, duration_s=None, song_name=None, singers=None, source='TestMusicClient', identifier=None, **kwargs):
    return SongInfo(source=source, song_name=song_name, singers=singers, ext=ext, file_size_bytes=file_size_bytes, duration_s=duration_s, identifier=identifier, **kwargs)


'''TestEstimateBitrateKbps'''
class TestEstimateBitrateKbps(unittest.TestCase):
    def test_normal_value(self):
        # 10_000_000 bytes over 240s -> 10000000*8/240/1000 = 333.33 kbps
        self.assertAlmostEqual(estimatebitratekbps(10_000_000, 240), 333.33, places=2)
    def test_exactly_320kbps(self):
        self.assertAlmostEqual(estimatebitratekbps(320_000 // 8, 1), 320.0, places=6)
    def test_none_inputs(self):
        self.assertIsNone(estimatebitratekbps(None, 240))
        self.assertIsNone(estimatebitratekbps(1000, None))
        self.assertIsNone(estimatebitratekbps(None, None))
    def test_invalid_inputs(self):
        self.assertIsNone(estimatebitratekbps(0, 240))
        self.assertIsNone(estimatebitratekbps(1000, 0))
        self.assertIsNone(estimatebitratekbps(-100, 240))
        self.assertIsNone(estimatebitratekbps('abc', 240))


'''TestAssessQuality'''
class TestAssessQuality(unittest.TestCase):
    def test_real_lossless(self):
        # ~25 MiB flac over 240s ~= 873kbps -> lossless
        level, score, fake = assessquality(makersonginfo(ext='flac', file_size_bytes=26_000_000, duration_s=240))
        self.assertEqual(level, 'lossless'); self.assertFalse(fake); self.assertGreater(score, 80)
    def test_hi_res(self):
        # ~90 MiB wav over 240s ~= 3000kbps -> hi-res
        level, _, fake = assessquality(makersonginfo(ext='wav', file_size_bytes=90_000_000, duration_s=240))
        self.assertEqual(level, 'hi-res'); self.assertFalse(fake)
    def test_fake_lossless(self):
        # flac that decodes to only ~200kbps -> fake lossless
        level, score, fake = assessquality(makersonginfo(ext='flac', file_size_bytes=6_000_000, duration_s=240))
        self.assertEqual(level, 'standard'); self.assertTrue(fake); self.assertEqual(score, 45.0)
    def test_high320(self):
        level, _, _ = assessquality(makersonginfo(ext='mp3', file_size_bytes=9_600_000, duration_s=240))
        self.assertEqual(level, 'high320')
    def test_standard(self):
        level, _, _ = assessquality(makersonginfo(ext='mp3', file_size_bytes=3_840_000, duration_s=240))
        self.assertEqual(level, 'standard')
    def test_low(self):
        level, _, _ = assessquality(makersonginfo(ext='mp3', file_size_bytes=500_000, duration_s=240))
        self.assertEqual(level, 'low')
    def test_claimed_lossless_without_measurements(self):
        level, score, fake = assessquality(makersonginfo(ext='flac'))
        self.assertEqual(level, 'claimed-lossless'); self.assertFalse(fake); self.assertEqual(score, 70.0)
    def test_unknown_without_measurements(self):
        level, _, _ = assessquality(makersonginfo(ext='mp3'))
        self.assertEqual(level, 'unknown')
    def test_unknown_without_ext(self):
        level, _, _ = assessquality(makersonginfo())
        self.assertEqual(level, 'unknown')
    def test_ext_case_and_dot_insensitive(self):
        level, _, _ = assessquality(makersonginfo(ext='.FLAC', file_size_bytes=26_000_000, duration_s=240))
        self.assertEqual(level, 'lossless')
    def test_lossless_set_matches_upstream(self):
        self.assertEqual(LOSSLESS_EXTENSIONS, {'flac', 'wav', 'alac', 'ape', 'wv', 'tta', 'dsf', 'dff'})


'''TestQualityScore'''
class TestQualityScore(unittest.TestCase):
    def test_better_quality_scores_higher(self):
        hi_res = makersonginfo(ext='wav', file_size_bytes=90_000_000, duration_s=240)
        lossless = makersonginfo(ext='flac', file_size_bytes=26_000_000, duration_s=240)
        mp3_320 = makersonginfo(ext='mp3', file_size_bytes=9_600_000, duration_s=240)
        fake = makersonginfo(ext='flac', file_size_bytes=6_000_000, duration_s=240)
        unknown = makersonginfo()
        self.assertGreater(qualityscore(hi_res), qualityscore(lossless))
        self.assertGreater(qualityscore(lossless), qualityscore(mp3_320))
        self.assertGreater(qualityscore(mp3_320), qualityscore(fake))
        self.assertGreater(qualityscore(fake), qualityscore(unknown))
    def test_unknown_tiebreak_by_file_size(self):
        small, large = makersonginfo(), makersonginfo(file_size_bytes=5_000_000)
        self.assertGreater(qualityscore(large), qualityscore(small))


'''TestIdentity'''
class TestIdentity(unittest.TestCase):
    def test_normalizeidentity(self):
        self.assertEqual(normalizeidentity('Hello World!'), 'helloworld')
        self.assertEqual(normalizeidentity('周杰伦 - 晴天'), '周杰伦晴天')
        self.assertEqual(normalizeidentity(None), '')
    def test_songidentity_groups_same_song(self):
        si1 = makersonginfo(song_name='晴 天', singers='周杰伦', ext='mp3')
        si2 = makersonginfo(song_name='晴天', singers='周 杰 伦', ext='flac')
        si3 = makersonginfo(song_name='夜曲', singers='周杰伦', ext='mp3')
        self.assertEqual(songidentity(si1), songidentity(si2))
        self.assertNotEqual(songidentity(si1), songidentity(si3))


'''TestBestTrackAndPick'''
class TestBestTrackAndPick(unittest.TestCase):
    def setUp(self):
        self.mp3_320 = makersonginfo(ext='mp3', file_size_bytes=9_600_000, duration_s=240, song_name='晴天', singers='周杰伦', source='NeteaseMusicClient', identifier='n1')
        self.flac = makersonginfo(ext='flac', file_size_bytes=26_000_000, duration_s=240, song_name='晴天', singers='周杰伦', source='QobuzMusicClient', identifier='q1')
        self.hi_res = makersonginfo(ext='wav', file_size_bytes=90_000_000, duration_s=240, song_name='晴天', singers='周杰伦', source='TIDALMusicClient', identifier='t1')
        self.fake = makersonginfo(ext='flac', file_size_bytes=6_000_000, duration_s=240, song_name='晴天', singers='周杰伦', source='KuwoMusicClient', identifier='k1')
    def test_besttrack_picks_highest_score(self):
        self.assertIs(besttrack([self.mp3_320, self.flac, self.hi_res]), self.hi_res)
        self.assertIs(besttrack([self.mp3_320, self.flac]), self.flac)
    def test_besttrack_fake_lossless_loses_to_mp3_320(self):
        self.assertIs(besttrack([self.fake, self.mp3_320]), self.mp3_320)
    def test_besttrack_empty(self):
        self.assertIsNone(besttrack([])); self.assertIsNone(besttrack([None, None]))
    def test_besttrack_policy_lossless_fallback(self):
        # no real lossless available -> fall back to best of all
        self.assertIs(besttrack([self.mp3_320, self.fake], policy='lossless'), self.mp3_320)
    def test_besttrack_policy_lossless_filter(self):
        self.assertIs(besttrack([self.mp3_320, self.flac], policy='lossless'), self.flac)
    def test_besttrack_policy_high320(self):
        low = makersonginfo(ext='mp3', file_size_bytes=1_000_000, duration_s=240, song_name='x', singers='y')
        self.assertIs(besttrack([low, self.mp3_320], policy='high320'), self.mp3_320)
        self.assertIs(besttrack([low], policy='high320'), low)
    def test_pickbesttracks_dedup_by_identity(self):
        other = makersonginfo(ext='mp3', file_size_bytes=9_600_000, duration_s=240, song_name='夜曲', singers='周杰伦', source='NeteaseMusicClient', identifier='n2')
        picked = pickbesttracks([self.mp3_320, self.flac, self.hi_res, other])
        self.assertEqual(len(picked), 2)
        self.assertIs(picked[0], self.hi_res); self.assertIs(picked[1], other)
    def test_pickbesttracks_preserves_first_seen_order(self):
        # "晴天" candidates collapse into one entry (best = hi-res), "夜曲" stays
        picked = pickbesttracks([self.mp3_320, other := makersonginfo(song_name='夜曲', singers='周杰伦', ext='mp3', identifier='n2', file_size_bytes=100, duration_s=100), self.hi_res])
        self.assertEqual([p.identifier for p in picked], ['t1', 'n2'])


'''TestFilterByQuality'''
class TestFilterByQuality(unittest.TestCase):
    def setUp(self):
        self.flac = makersonginfo(ext='flac', file_size_bytes=26_000_000, duration_s=240, song_name='a', singers='b')
        self.mp3_320 = makersonginfo(ext='mp3', file_size_bytes=9_600_000, duration_s=240, song_name='a', singers='b')
        self.mp3_128 = makersonginfo(ext='mp3', file_size_bytes=3_840_000, duration_s=240, song_name='a', singers='b')
    def test_best_keeps_everything(self):
        items = [self.flac, self.mp3_320, self.mp3_128]
        self.assertEqual(filterbyquality(items, 'best'), items)
        self.assertEqual(filterbyquality(items, 'standard'), items)
        self.assertEqual(filterbyquality(None, 'best'), [])
    def test_lossless_filter(self):
        filtered = filterbyquality([self.flac, self.mp3_320, self.mp3_128], 'lossless')
        self.assertEqual(filtered, [self.flac])
    def test_high320_filter(self):
        filtered = filterbyquality([self.flac, self.mp3_320, self.mp3_128], 'high320')
        self.assertEqual(filtered, [self.flac, self.mp3_320])
    def test_filter_ranks_table(self):
        self.assertLess(QUALITY_LEVEL_RANKS['unknown'], QUALITY_FILTER_RANKS['lossless'])
        self.assertEqual(QUALITY_FILTER_RANKS['best'], -1)


'''TestFormatQualityLabel'''
class TestFormatQualityLabel(unittest.TestCase):
    def test_fake_label(self):
        self.assertEqual(formatqualitylabel(makersonginfo(ext='flac', file_size_bytes=6_000_000, duration_s=240)), 'FAKE!')
    def test_label_with_bitrate(self):
        label = formatqualitylabel(makersonginfo(ext='flac', file_size_bytes=26_000_000, duration_s=240))
        self.assertTrue(label.startswith('Lossless@'))
    def test_label_unknown(self):
        self.assertEqual(formatqualitylabel(makersonginfo()), 'Unknown')


'''TestStripHelpers'''
class TestStripHelpers(unittest.TestCase):
    def test_stripprefix(self):
        self.assertEqual(stripprefix('.flac', '.'), 'flac')
        self.assertEqual(stripprefix('flac', '.'), 'flac')
        self.assertEqual(stripprefix(None, '.'), '')
    def test_stripsuffix(self):
        self.assertEqual(stripsuffix('NeteaseMusicClient', 'MusicClient'), 'Netease')
        self.assertEqual(stripsuffix('Netease', 'MusicClient'), 'Netease')
        self.assertEqual(stripsuffix(None, 'MusicClient'), '')
        self.assertEqual(stripsuffix('abc', ''), 'abc')


if __name__ == '__main__':
    unittest.main()
