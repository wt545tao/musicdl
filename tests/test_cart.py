'''
Function:
    Tests for the persistent batch download cart (musicdl.modules.utils.cart)
Author:
    tunefetch contributors
License:
    PolyForm-Noncommercial-1.0.0 (inherited from musicdl)
'''
import os
import json
import tempfile
import unittest
from musicdl.modules import SongInfo
from musicdl.modules.utils.cart import DownloadCart


'''helpers'''
def makesong(identifier=None, song_name='晴天', singers='周杰伦', ext='mp3', source='NeteaseMusicClient', work_dir='./', **kwargs):
    return SongInfo(source=source, song_name=song_name, singers=singers, ext=ext, identifier=identifier, work_dir=work_dir, **kwargs)


'''TestCartAdd'''
class TestCartAdd(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
    def test_add_returns_added_count(self):
        cart = DownloadCart(work_dir=self.tmpdir)
        added = cart.add([makesong('a'), makesong('b')])
        self.assertEqual(added, 2); self.assertEqual(len(cart), 2)
    def test_add_dedup_by_identifier(self):
        cart = DownloadCart(work_dir=self.tmpdir)
        cart.add([makesong('a')])
        self.assertEqual(cart.add([makesong('a')]), 0)
        self.assertEqual(cart.add([makesong('a', ext='flac')]), 0)  # identifier wins over ext
    def test_add_dedup_without_identifier(self):
        cart = DownloadCart(work_dir=self.tmpdir)
        cart.add([makesong(None)])
        self.assertEqual(cart.add([makesong(None)]), 0)
        self.assertEqual(cart.add([makesong(None, ext='flac')]), 1)  # different ext -> different identity
    def test_add_accepts_dicts(self):
        cart = DownloadCart(work_dir=self.tmpdir)
        raw = makesong('a').todict()
        self.assertEqual(cart.add([raw]), 1)
        self.assertIsInstance(cart.items[0], SongInfo)
    def test_add_skips_none(self):
        cart = DownloadCart(work_dir=self.tmpdir)
        self.assertEqual(cart.add([None, makesong('a'), None]), 1)
    def test_add_expands_episodes(self):
        parent = makesong('p', ext=None)
        parent.episodes = [makesong('e1', song_name='ep1'), makesong('e2', song_name='ep2')]
        cart = DownloadCart(work_dir=self.tmpdir)
        self.assertEqual(cart.add([parent]), 2)
        self.assertEqual([si.song_name for si in cart.items], ['ep1', 'ep2'])
    def test_add_persists(self):
        cart = DownloadCart(work_dir=self.tmpdir)
        cart.add([makesong('a')])
        self.assertTrue(os.path.isfile(cart.cart_file))


'''TestCartRemove'''
class TestCartRemove(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.cart = DownloadCart(work_dir=self.tmpdir)
        self.cart.add([makesong('a', song_name='a'), makesong('b', song_name='b'), makesong('c', song_name='c')])
    def test_remove_by_indices(self):
        self.assertEqual(self.cart.remove(indices=[1, 3]), 2)
        self.assertEqual([si.song_name for si in self.cart.items], ['b'])
    def test_remove_by_song_infos(self):
        self.assertEqual(self.cart.remove(song_infos=[makesong('b', song_name='b')]), 1)
        self.assertEqual([si.song_name for si in self.cart.items], ['a', 'c'])
    def test_remove_invalid_indices_ignored(self):
        self.assertEqual(self.cart.remove(indices=[0, 99, 'x']), 0)
        self.assertEqual(len(self.cart), 3)
    def test_clear(self):
        self.assertEqual(self.cart.clear(), 3)
        self.assertEqual(len(self.cart), 0)
        self.assertEqual(self.cart.clear(), 0)
    def test_remove_nothing(self):
        self.assertEqual(self.cart.remove(), 0)


'''TestCartPersistence'''
class TestCartPersistence(unittest.TestCase):
    def test_save_load_roundtrip(self):
        tmpdir = tempfile.mkdtemp()
        cart1 = DownloadCart(work_dir=tmpdir)
        cart1.add([makesong('a', work_dir=tmpdir), makesong('b', ext='flac', work_dir=tmpdir)])
        cart2 = DownloadCart(cart_file=cart1.cart_file)
        self.assertEqual(len(cart2), 2)
        self.assertEqual([si.identifier for si in cart2.items], ['a', 'b'])
        self.assertEqual([si.ext for si in cart2.items], ['mp3', 'flac'])
    def test_load_with_episodes(self):
        tmpdir = tempfile.mkdtemp()
        parent = makesong('p', work_dir=tmpdir)
        parent.episodes = [makesong('e1', work_dir=tmpdir)]
        cart1 = DownloadCart(cart_file=os.path.join(tmpdir, 'x.json'))
        cart1.items = [parent]; cart1.save()
        cart2 = DownloadCart(cart_file=cart1.cart_file)
        self.assertEqual(len(cart2), 1)
        self.assertEqual(len(cart2.items[0].episodes), 1)
    def test_load_corrupted_file_tolerated(self):
        tmpdir = tempfile.mkdtemp()
        cart_file = os.path.join(tmpdir, '.cart.json')
        with open(cart_file, 'w', encoding='utf-8') as fp: fp.write('{not valid json!!!')
        cart = DownloadCart(cart_file=cart_file)
        self.assertEqual(len(cart), 0)
    def test_load_nonexistent_file(self):
        tmpdir = tempfile.mkdtemp()
        cart = DownloadCart(cart_file=os.path.join(tmpdir, 'missing.json'))
        self.assertEqual(len(cart), 0)
    def test_saved_json_is_readable(self):
        tmpdir = tempfile.mkdtemp()
        cart = DownloadCart(work_dir=tmpdir)
        cart.add([makesong('a', work_dir=tmpdir)])
        with open(cart.cart_file, 'r', encoding='utf-8') as fp: data = json.load(fp)
        self.assertIsInstance(data, list); self.assertEqual(len(data), 1)
        self.assertEqual(data[0]['identifier'], 'a')
    def test_remove_and_clear_persist(self):
        tmpdir = tempfile.mkdtemp()
        cart = DownloadCart(work_dir=tmpdir)
        cart.add([makesong('a'), makesong('b')])
        cart.remove(indices=[1])
        cart_reloaded = DownloadCart(cart_file=cart.cart_file)
        self.assertEqual(len(cart_reloaded), 1)
        cart_reloaded.clear()
        self.assertEqual(len(DownloadCart(cart_file=cart.cart_file)), 0)


'''TestCartProtocol'''
class TestCartProtocol(unittest.TestCase):
    def test_iteration_and_len(self):
        tmpdir = tempfile.mkdtemp()
        cart = DownloadCart(work_dir=tmpdir)
        cart.add([makesong('a'), makesong('b')])
        self.assertEqual(len(cart), 2)
        self.assertEqual([si.identifier for si in cart], ['a', 'b'])
    def test_summary_rows(self):
        tmpdir = tempfile.mkdtemp()
        cart = DownloadCart(work_dir=tmpdir)
        cart.add([makesong('a')])
        rows = cart.summary()
        self.assertEqual(rows[0]['idx'], 1)
        self.assertIsInstance(rows[0]['song_info'], SongInfo)
    def test_keyof(self):
        with_identifier = makesong('a')
        without_identifier = makesong(None)
        self.assertEqual(DownloadCart.keyof(with_identifier), ('NeteaseMusicClient', 'a'))
        self.assertEqual(DownloadCart.keyof(without_identifier), ('NeteaseMusicClient', '晴天', '周杰伦', 'mp3'))


if __name__ == '__main__':
    unittest.main()
