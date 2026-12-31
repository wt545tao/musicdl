'''
Function:
    Offline self-test for the webstation (no network access required).
    1. TOTP correctness against the official RFC 6238 test vectors.
    2. Full station flow through Flask's test client with a fake musicdl
       client injected: setup -> login -> search -> cart -> download -> library,
       plus replay protection, drift tolerance and login rate limiting.
Author:
    tunefetch contributors (built on CharlesPikachu/musicdl)
License:
    PolyForm-Noncommercial-1.0.0 (inherited from musicdl)
'''
from __future__ import annotations
import os
import sys
import json
import time
import shutil
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for p in (HERE, ROOT):
    if p not in sys.path: sys.path.insert(0, p)

import totp
from musicdl.modules import SongInfo
from app import Station, create_app, Station as _Station  # noqa: F401  (app import also wires sys.path)


RFC_SECRET_ASCII = b'12345678901234567890'
RFC_SECRET_B32 = 'GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ'
RFC_VECTORS_8 = [(59, '94287082'), (1111111109, '07081804'), (1111111111, '14050471'),
                 (1234567890, '89005924'), (2000000000, '69279037'), (20000000000, '65353130')]
RFC_VECTORS_6 = [(59, '287082'), (1111111109, '081804'), (1234567890, '005924')]


'''TestTotp'''
class TestTotp(unittest.TestCase):
    def test_rfc6238_vectors_8_digits(self):
        for ts, expected in RFC_VECTORS_8:
            self.assertEqual(totp.totp_at(RFC_SECRET_B32, ts, digits=8), expected, 't=%d' % ts)
    def test_rfc6238_vectors_6_digits(self):
        for ts, expected in RFC_VECTORS_6:
            self.assertEqual(totp.totp_at(RFC_SECRET_B32, ts, digits=6), expected, 't=%d' % ts)
    def test_secret_roundtrip(self):
        secret = totp.new_secret()
        self.assertEqual(len(totp.totp_at(secret, 1000)), 6)
        code = totp.totp_at(secret, 1000)
        ok, timestep = totp.verify(secret, code, at=1000)
        self.assertTrue(ok); self.assertEqual(timestep, 33)
    def test_verify_window_and_replay(self):
        secret, at = totp.new_secret(), 100000.0
        ok, t0 = totp.verify(secret, totp.totp_at(secret, at + 25), window=1, at=at)  # future drift, within window
        self.assertTrue(ok)
        ok, _ = totp.verify(secret, '000000', at=at)
        self.assertFalse(ok)
        code = totp.totp_at(secret, at)
        ok, t1 = totp.verify(secret, code, at=at, exclude_timestep=-1)
        self.assertTrue(ok)
        ok, _ = totp.verify(secret, code, at=at, exclude_timestep=t1)  # same code rejected
        self.assertFalse(ok)
        ok, _ = totp.verify(secret, totp.totp_at(secret, at + 30), at=at, exclude_timestep=t1)  # next period fine
        self.assertTrue(ok)
    def test_bad_inputs(self):
        secret = totp.new_secret()
        for bad in ('', '12345', '1234567', 'abcdef', '12 456'):
            self.assertFalse(totp.verify(secret, bad, at=1000.0)[0], repr(bad))
    def test_otpauth_uri(self):
        uri = totp.otpauth_uri(RFC_SECRET_B32, 'listener', '拾音小站')
        self.assertTrue(uri.startswith('otpauth://totp/'))
        self.assertIn('secret=' + RFC_SECRET_B32, uri)
        self.assertIn('digits=6', uri)
        self.assertIn('period=30', uri)


'''FakeSourceClient'''
class FakeSourceClient():
    '''mimics BaseMusicClient.search / BaseMusicClient.download without any network'''
    def __init__(self, source, download_dir, download_delay=0.0):
        self.source, self.download_dir, self.counter, self.download_delay = source, download_dir, 0, download_delay
    def search(self, keyword, num_threadings=5, request_overrides=None, rule=None, **kwargs):
        self.counter += 1
        base = {'singers': '测试歌手', 'duration_s': 240, 'duration': '04:00', 'download_url_status': {'ok': True}}
        return [
            SongInfo(source=self.source, song_name='晴天', ext='mp3', file_size='9.6MB', file_size_bytes=9600000, identifier='mp3-%d' % self.counter, download_url='http://fake/%s.mp3' % keyword, **base),
            SongInfo(source=self.source, song_name='晴天', ext='flac', file_size='26MB', file_size_bytes=26000000, identifier='flac-%d' % self.counter, download_url='http://fake/%s.flac' % keyword, **base),
        ]
    def download(self, song_infos, num_threadings=5, request_overrides=None, auto_supplement_song=True):
        done = []
        for si in song_infos:
            if self.download_delay: time.sleep(self.download_delay)
            si.work_dir = self.download_dir
            with open(si.save_path, 'wb') as fp: fp.write(b'FAKEAUDIO-' + str(si.ext).encode())
            done.append(si)
        return done


'''FakeMusicClient'''
class FakeMusicClient():
    def __init__(self, sources, download_dir, download_delay=0.0):
        self.music_clients = {s: FakeSourceClient(s, download_dir, download_delay=download_delay) for s in sources}
    def parseplaylist(self, url):
        base = {'singers': '歌单歌手', 'duration_s': 240, 'duration': '04:00', 'download_url_status': {'ok': True}}
        return [
            SongInfo(source='MiguMusicClient', song_name='歌单曲目一', ext='flac', file_size='26MB', file_size_bytes=26000000, identifier='pl-1', download_url='http://fake/pl1.flac', **base),
            SongInfo(source='MiguMusicClient', song_name='歌单曲目二', ext='mp3', file_size='9.6MB', file_size_bytes=9600000, identifier='pl-2', download_url='http://fake/pl2.mp3', **base),
        ]


'''TestStationFlow'''
class TestStationFlow(unittest.TestCase):
    def setUp(self):
        self.instance_dir = tempfile.mkdtemp(prefix='webstation-test-')
        self.now = 1700000000.0
        self.station = Station(
            instance_dir=self.instance_dir,
            client_factory=lambda: FakeMusicClient(self.station_cfg_sources(), os.path.join(self.instance_dir, 'downloads')),
            totp_now=lambda: self.now,
        )
        self.app = create_app(self.station)
        self.app.testing = True
        self.client = self.app.test_client()
    def tearDown(self):
        shutil.rmtree(self.instance_dir, ignore_errors=True)
    @staticmethod
    def station_cfg_sources():
        return ['MiguMusicClient', 'NeteaseMusicClient']
    def code(self, offset=0):
        return totp.totp_at(self.station.auth.totp_secret, self.now + 30 * offset)
    def login(self, offset=0):
        return self.client.post('/login', data={'code': self.code(offset)}, follow_redirects=False)
    def activate(self):
        return self.client.post('/setup', data={'code': self.code()}, follow_redirects=False)
    def test_rfc_flow(self):
        # unauthenticated access redirects to setup (not activated yet), then to login once activated
        resp = self.client.get('/')
        self.assertEqual(resp.status_code, 302)
        self.assertIn('/setup', resp.headers['Location'])
        resp = self.client.get('/setup')
        self.assertEqual(resp.status_code, 200)
        secret = self.station.auth.totp_secret
        spaced = ' '.join(secret[i:i + 4] for i in range(0, len(secret), 4))
        self.assertIn(spaced.encode(), resp.data)
        # wrong code is rejected
        resp = self.client.post('/setup', data={'code': '000000'})
        self.assertEqual(resp.status_code, 200)
        self.assertIn('验证码不正确', resp.data.decode('utf-8'))
        self.assertFalse(self.station.auth.activated)
        # correct code activates and logs in
        resp = self.activate()
        self.assertEqual(resp.status_code, 302)
        self.assertIn('/', resp.headers['Location'])
        self.assertTrue(self.station.auth.activated)
        # index renders with sources data
        resp = self.client.get('/')
        self.assertEqual(resp.status_code, 200)
        self.assertIn('拾音小站'.encode(), resp.data)
        self.assertIn('MiguMusicClient'.encode(), resp.data)
        # api rejects unauthenticated callers
        fresh = create_app(Station(instance_dir=tempfile.mkdtemp(prefix='webstation-test-'), client_factory=lambda: None, totp_now=lambda: self.now))
        fresh.testing = True
        resp = fresh.test_client().get('/api/library')
        self.assertEqual(resp.status_code, 401)
    def test_login_drift_replay_and_ratelimit(self):
        self.activate(); self.client.get('/logout')
        resp = self.client.get('/')
        self.assertEqual(resp.status_code, 302)
        self.assertIn('/login', resp.headers['Location'])
        # drift tolerance: after activation consumed timestep T0, move to T0+2;
        # a code from T0+1 (previous window, within window=1, newer than last accepted) verifies
        self.now += 60
        resp = self.login(offset=-1)
        self.assertEqual(resp.status_code, 302)
        self.assertIn('/', resp.headers['Location'])
        self.client.get('/logout')
        # replay: the same code must not work twice
        code = self.code()
        resp = self.client.post('/login', data={'code': code})
        self.assertEqual(resp.status_code, 302)
        self.client.get('/logout')
        resp = self.client.post('/login', data={'code': code})
        self.assertEqual(resp.status_code, 200)
        self.assertIn('验证码不正确', resp.data.decode('utf-8'))
        # a *newer* code still works after the replay rejection
        self.now += 30
        resp = self.login()
        self.assertEqual(resp.status_code, 302)
        # rate limiting: 10 more bad attempts get throttled
        self.client.get('/logout')
        self.now += 30
        for _ in range(10):
            resp = self.client.post('/login', data={'code': '000000'})
            self.assertIn(resp.status_code, (200,))
        resp = self.client.post('/login', data={'code': self.code()})
        self.assertIn('频繁', resp.data.decode('utf-8'))
    def test_secrets_never_written_to_files(self):
        '''production requirement: no key/session material may be persisted; secrets come from env or RAM'''
        instance_dir = tempfile.mkdtemp(prefix='webstation-test-')
        try:
            known_totp, known_flask = totp.new_secret(20), 'f' * 64
            station = Station(instance_dir=instance_dir, env={'STATION_TOTP_SECRET': known_totp, 'STATION_FLASK_SECRET': known_flask},
                              client_factory=lambda: FakeMusicClient(['MiguMusicClient'], os.path.join(instance_dir, 'downloads')),
                              totp_now=lambda: 2000000000.0)
            app = create_app(station)
            app.testing = True
            client = app.test_client()
            # env-provided secrets are used verbatim
            self.assertEqual(station.auth.totp_secret, known_totp)
            self.assertEqual(station.auth.flask_secret, known_flask)
            # activate and confirm no secret material ever lands on disk
            resp = client.post('/setup', data={'code': totp.totp_at(known_totp, 2000000000.0)})
            self.assertEqual(resp.status_code, 302)
            for name in os.listdir(instance_dir):
                if not os.path.isfile(os.path.join(instance_dir, name)): continue
                with open(os.path.join(instance_dir, name), 'rb') as fp: blob = fp.read()
                self.assertNotIn(known_totp.encode(), blob, name)
                self.assertNotIn(known_flask.encode(), blob, name)
            self.assertFalse(os.path.exists(os.path.join(instance_dir, 'secret.json')))
            # activation state is RAM-only: a restarted station is unactivated again
            station2 = Station(instance_dir=instance_dir, env={'STATION_TOTP_SECRET': known_totp, 'STATION_FLASK_SECRET': known_flask},
                               client_factory=lambda: None, totp_now=lambda: 2000000000.0)
            self.assertFalse(station2.auth.activated)
        finally:
            shutil.rmtree(instance_dir, ignore_errors=True)
    def test_setup_loopback_only(self):
        '''the provisioning page shows the TOTP secret, so it must not be served to remote clients'''
        self.assertFalse(self.station.auth.activated)
        resp = self.client.get('/setup', environ_base={'REMOTE_ADDR': '10.0.0.5'})
        self.assertEqual(resp.status_code, 403)
        resp = self.client.post('/setup', data={'code': '123456'}, environ_base={'REMOTE_ADDR': '10.0.0.5'})
        self.assertEqual(resp.status_code, 403)
        resp = self.client.get('/setup')  # test client defaults to 127.0.0.1
        self.assertEqual(resp.status_code, 200)
    def test_classic_nojs_flow(self):
        '''the no-JavaScript fallback: plain forms, server-rendered pages, meta-refresh polling'''
        self.activate()
        resp = self.client.post('/classic/search', data={'keyword': '晴天', 'sources': ['MiguMusicClient', 'NeteaseMusicClient']})
        self.assertEqual(resp.status_code, 302)
        job_url = resp.headers['Location']
        job_id = job_url.rstrip('/').rsplit('/', 1)[-1]
        deadline = time.time() + 5.0
        while time.time() < deadline:
            resp = self.client.get(job_url)
            self.assertEqual(resp.status_code, 200)
            if '正在搜索' not in resp.data.decode('utf-8'): break
            time.sleep(0.1)
        html = resp.data.decode('utf-8')
        self.assertIn('晴天', html)
        self.assertIn('全部入队', html)
        # add every result via the all=1 form (auto-best collapses to one flac)
        resp = self.client.post('/classic/cart/add', data={'job_id': job_id, 'all': '1'})
        self.assertEqual(resp.status_code, 302)
        resp = self.client.get('/classic/queue')
        self.assertIn('Lossless', resp.data.decode('utf-8'))
        # download via the form, poll the queue page until done
        resp = self.client.post('/classic/cart/download', data={})
        self.assertEqual(resp.status_code, 302)
        dl_url = resp.headers['Location']
        deadline = time.time() + 5.0
        while time.time() < deadline:
            resp = self.client.get(dl_url)
            if '下载完成' in resp.data.decode('utf-8'): break
            time.sleep(0.1)
        self.assertIn('下载完成', resp.data.decode('utf-8'))
        # library page lists the file with play/download links
        resp = self.client.get('/classic/library')
        html = resp.data.decode('utf-8')
        self.assertIn('晴天', html)
        self.assertIn('/file/', html)
        # validation errors render back onto the search page
        resp = self.client.post('/classic/search', data={'keyword': '', 'sources': []})
        self.assertEqual(resp.status_code, 200)
        self.assertIn('请输入搜索关键词', resp.data.decode('utf-8'))
    def test_static_assets_executable_mime(self):
        '''regression: a registry-corrupted .js mapping once made Flask serve app.js as
        text/plain, and with X-Content-Type-Options: nosniff the browser silently
        refused to execute it, so the whole page had no event handlers at all'''
        self.activate()
        resp = self.client.get('/static/app.js?v=4')
        self.assertEqual(resp.status_code, 200)
        self.assertIn('javascript', resp.headers['Content-Type'],
                      'app.js must be served as javascript, got %s' % resp.headers['Content-Type'])
        resp = self.client.get('/static/style.css?v=4')
        self.assertIn('text/css', resp.headers['Content-Type'])
    def test_search_cart_download_library(self):
        self.activate()
        # search
        resp = self.client.post('/api/search', json={'keyword': '周杰伦', 'sources': ['MiguMusicClient', 'NeteaseMusicClient']})
        self.assertEqual(resp.status_code, 200)
        job_id = resp.get_json()['job_id']
        payload = self._poll(self.client, '/api/search/' + job_id)
        self.assertEqual(payload['status'], 'done')
        self.assertEqual(payload['count'], 4)  # 2 sources x (mp3 + flac)
        items = payload['items']
        by_ext = {it['ext']: it for it in items}
        self.assertEqual(by_ext['mp3']['quality'], '320kbps')
        self.assertEqual(by_ext['flac']['quality'], 'Lossless')
        self.assertTrue(all(it['is_best'] for it in items if it['ext'] == 'flac'))   # tied flacs share the badge
        self.assertFalse(any(it['is_best'] for it in items if it['ext'] == 'mp3'))
        # lossless filter keeps only the flac rows
        resp = self.client.get('/api/search/%s?policy=lossless' % job_id)
        self.assertEqual(resp.get_json()['count'], 2)
        self.assertTrue(all(it['ext'] == 'flac' for it in resp.get_json()['items']))
        # cart add with auto-best upgrades the mp3 to the flac version
        mp3_key, flac_key = by_ext['mp3']['key'], by_ext['flac']['key']
        resp = self.client.post('/api/cart/add', json={'job_id': job_id, 'keys': [mp3_key], 'best': True})
        self.assertEqual(resp.get_json()['added'], 1)
        cart = self.client.get('/api/cart').get_json()
        self.assertEqual(cart['count'], 1)
        self.assertEqual(cart['items'][0]['quality'], 'Lossless')
        # adding the same identity again is a no-op (dedup)
        resp = self.client.post('/api/cart/add', json={'job_id': job_id, 'keys': [flac_key], 'best': True})
        self.assertEqual(resp.get_json()['added'], 0)
        # download runs through the fake client, files land in the library
        resp = self.client.post('/api/cart/download', json={})
        self.assertEqual(resp.status_code, 200)
        dl_id = resp.get_json()['job_id']
        payload = self._poll(self.client, '/api/download/' + dl_id)
        self.assertEqual(payload['status'], 'done')
        self.assertEqual(len(payload['files']), 1)
        rel = payload['files'][0]['rel']
        self.assertFalse(rel.startswith('..'))  # rel must stay inside the download dir
        # successful downloads are removed from the cart
        self.assertEqual(self.client.get('/api/cart').get_json()['count'], 0)
        # library lists the file, /file serves its bytes
        lib = self.client.get('/api/library').get_json()
        self.assertEqual(len(lib['files']), 1)
        self.assertEqual(lib['files'][0]['rel'], rel)
        resp = self.client.get('/file/' + rel)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data, b'FAKEAUDIO-flac')
        # path traversal is blocked
        resp = self.client.get('/file/..%2fsecret.json')
        self.assertIn(resp.status_code, (404, 400))
        # download on empty cart is rejected
        resp = self.client.post('/api/cart/download', json={})
        self.assertEqual(resp.status_code, 400)
        # batch add: all four keys at once; they share one song identity, so auto-best
        # collapses them into the single best flac (pickbesttracks semantics)
        resp = self.client.post('/api/cart/add', json={'job_id': job_id, 'keys': [it['key'] for it in items], 'best': True})
        self.assertEqual(resp.get_json()['added'], 1)
        cart = self.client.get('/api/cart').get_json()
        self.assertEqual(cart['count'], 1)
        self.assertTrue(all(it['quality'] == 'Lossless' for it in cart['items']))
        # batch remove clears them in one call
        resp = self.client.post('/api/cart/remove', json={'indices': [1]})
        self.assertEqual(resp.get_json()['removed'], 1)
        self.assertEqual(self.client.get('/api/cart').get_json()['count'], 0)
    def test_playlist_flow(self):
        '''playlist parsing reuses the search-job pipeline: batch add + batch download work unchanged'''
        self.activate()
        resp = self.client.post('/api/playlist', json={'url': 'https://music.163.com/#/playlist?id=1'})
        self.assertEqual(resp.status_code, 200)
        job_id = resp.get_json()['job_id']
        payload = self._poll(self.client, '/api/search/' + job_id)
        self.assertEqual(payload['status'], 'done')
        self.assertEqual(payload['keyword'], '歌单解析')
        self.assertEqual(payload['count'], 2)
        resp = self.client.post('/api/cart/add', json={'job_id': job_id, 'keys': [it['key'] for it in payload['items']], 'best': True})
        self.assertEqual(resp.get_json()['added'], 2)
        resp = self.client.post('/api/cart/download', json={})
        self.assertEqual(resp.status_code, 200)
        payload = self._poll(self.client, '/api/download/' + resp.get_json()['job_id'])
        self.assertEqual(payload['status'], 'done')
        self.assertEqual(len(payload['files']), 2)
        self.assertEqual(len(self.client.get('/api/library').get_json()['files']), 2)
        self.assertEqual(self.client.get('/api/cart').get_json()['count'], 0)
        # empty url rejected
        resp = self.client.post('/api/playlist', json={'url': ''})
        self.assertEqual(resp.status_code, 400)
    def test_download_singleflight(self):
        '''a second download job must be rejected while one is running (no double download of the same cart)'''
        instance_dir = tempfile.mkdtemp(prefix='webstation-test-')
        try:
            station = Station(instance_dir=instance_dir,
                              client_factory=lambda: FakeMusicClient(['MiguMusicClient'], os.path.join(instance_dir, 'downloads'), download_delay=1.5),
                              totp_now=lambda: 2000000000.0)
            app = create_app(station)
            app.testing = True
            client = app.test_client()
            client.post('/setup', data={'code': totp.totp_at(station.auth.totp_secret, 2000000000.0)})
            resp = client.post('/api/search', json={'keyword': 'x', 'sources': ['MiguMusicClient']})
            job_id = resp.get_json()['job_id']
            payload = self._poll(client, '/api/search/' + job_id)
            client.post('/api/cart/add', json={'job_id': job_id, 'keys': [it['key'] for it in payload['items']], 'best': False})
            resp = client.post('/api/cart/download', json={})
            self.assertEqual(resp.status_code, 200)
            first_id = resp.get_json()['job_id']
            resp = client.post('/api/cart/download', json={})
            self.assertEqual(resp.status_code, 400)
            self.assertIn('进行中', resp.get_json()['error'])
            payload = self._poll(client, '/api/download/' + first_id, timeout=20.0)
            self.assertEqual(payload['status'], 'done')
            # after completion the cart is empty; a new download request fails with a different error
            resp = client.post('/api/cart/download', json={})
            self.assertEqual(resp.status_code, 400)
            self.assertIn('队列为空', resp.get_json()['error'])
        finally:
            shutil.rmtree(instance_dir, ignore_errors=True)
    def test_search_concurrent_limit(self):
        '''at most MAX_CONCURRENT_SEARCH_JOBS search jobs may run at once'''
        instance_dir = tempfile.mkdtemp(prefix='webstation-test-')
        try:
            with open(os.path.join(instance_dir, 'config.json'), 'w', encoding='utf-8') as fp:
                json.dump({'sources': ['MiguMusicClient'], 'search_timeout_per_source': 10}, fp)
            class SlowSourceClient(FakeSourceClient):
                def search(self, keyword, **kwargs):
                    time.sleep(3)
                    return []
            class SlowMusicClient():
                def __init__(self):
                    self.music_clients = {'MiguMusicClient': SlowSourceClient('MiguMusicClient', os.path.join(instance_dir, 'downloads'))}
            station = Station(instance_dir=instance_dir, client_factory=lambda: SlowMusicClient(), totp_now=lambda: 2000000000.0)
            app = create_app(station)
            app.testing = True
            client = app.test_client()
            client.post('/setup', data={'code': totp.totp_at(station.auth.totp_secret, 2000000000.0)})
            job_ids = []
            for i in range(3):
                resp = client.post('/api/search', json={'keyword': 'x%d' % i, 'sources': ['MiguMusicClient']})
                self.assertEqual(resp.status_code, 200)
                job_ids.append(resp.get_json()['job_id'])
            resp = client.post('/api/search', json={'keyword': 'overflow', 'sources': ['MiguMusicClient']})
            self.assertEqual(resp.status_code, 400)
            self.assertIn('进行中', resp.get_json()['error'])
            for jid in job_ids:
                self.assertEqual(self._poll(client, '/api/search/' + jid, timeout=20.0)['status'], 'done')
            resp = client.post('/api/search', json={'keyword': 'again', 'sources': ['MiguMusicClient']})
            self.assertEqual(resp.status_code, 200)
        finally:
            shutil.rmtree(instance_dir, ignore_errors=True)
    def test_search_validation(self):
        self.activate()
        resp = self.client.post('/api/search', json={'keyword': '', 'sources': []})
        self.assertEqual(resp.status_code, 400)
        resp = self.client.post('/api/search', json={'keyword': 'x', 'sources': ['NoSuchMusicClient']})
        self.assertEqual(resp.status_code, 400)
        resp = self.client.get('/api/search/deadbeef0000')
        self.assertEqual(resp.status_code, 404)
    def test_search_watchdog(self):
        '''a hanging source must not freeze the job: the watchdog completes it with a timeout error'''
        import time as _time
        instance_dir = tempfile.mkdtemp(prefix='webstation-test-')
        try:
            with open(os.path.join(instance_dir, 'config.json'), 'w', encoding='utf-8') as fp:
                json.dump({'sources': ['MiguMusicClient', 'NeteaseMusicClient'], 'search_timeout_per_source': 1}, fp)
            class SlowSourceClient(FakeSourceClient):
                def search(self, keyword, **kwargs):
                    _time.sleep(30)
                    return []
            class MixedClient():
                def __init__(self):
                    self.music_clients = {
                        'MiguMusicClient': FakeSourceClient('MiguMusicClient', os.path.join(instance_dir, 'downloads')),
                        'NeteaseMusicClient': SlowSourceClient('NeteaseMusicClient', os.path.join(instance_dir, 'downloads')),
                    }
            station = Station(instance_dir=instance_dir, client_factory=lambda: MixedClient(), totp_now=lambda: 2000000000.0)
            app = create_app(station)
            app.testing = True
            client = app.test_client()
            resp = client.post('/setup', data={'code': totp.totp_at(station.auth.totp_secret, 2000000000.0)})
            self.assertEqual(resp.status_code, 302)
            resp = client.post('/api/search', json={'keyword': 'x', 'sources': ['MiguMusicClient', 'NeteaseMusicClient']})
            job_id = resp.get_json()['job_id']
            payload = self._poll(client, '/api/search/' + job_id, timeout=10.0)
            self.assertEqual(payload['status'], 'done')
            self.assertEqual(payload['count'], 2)  # the healthy source's results are intact
            netease = [s for s in payload['sources'] if s['id'] == 'NeteaseMusicClient'][0]
            self.assertTrue(netease['done'])
            self.assertIn('超时', netease['error'])
        finally:
            shutil.rmtree(instance_dir, ignore_errors=True)
    def _poll(self, client, url, timeout=5.0):
        import time as _time
        deadline = _time.time() + timeout
        while _time.time() < deadline:
            payload = client.get(url).get_json()
            if payload.get('status') in ('done', 'error'): return payload
            _time.sleep(0.05)
        raise AssertionError('poll timeout for %s' % url)


if __name__ == '__main__':
    unittest.main(verbosity=2)
