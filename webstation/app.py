'''
Function:
    Tunefetch WebStation - a personal online music site built on musicdl.
    Access is protected by an Authenticator (TOTP) login, search/download
    capabilities are inherited from the musicdl library, and the UI is a
    fresh minimal single page.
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
import uuid
import base64
import secrets
import threading
import functools
from datetime import timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path: sys.path.insert(0, ROOT)

from flask import Flask, request, session, redirect, url_for, jsonify, render_template, send_from_directory, abort
from musicdl import musicdl as musicdl_pkg
from musicdl.modules import (
    DownloadCart, SongInfo, MusicClientBuilder, assessquality, formatqualitylabel, qualityscore, songidentity,
    QUALITY_LEVEL_RANKS, QUALITY_FILTER_RANKS,
)
import totp as totp_mod


'''mimetypes hardening'''
# some Windows machines map .js to text/plain in the registry, which Python's
# mimetypes module picks up; the script is then served with a non-executable
# Content-Type and, combined with X-Content-Type-Options: nosniff, browsers
# silently refuse to execute it (no console error beyond a MIME warning).
# registering the correct types up front makes static serving deterministic.
import mimetypes
mimetypes.add_type('text/javascript', '.js')
mimetypes.add_type('text/css', '.css')


'''settings'''
AUDIO_EXTS = {'mp3', 'flac', 'wav', 'm4a', 'aac', 'ogg', 'ape', 'alac', 'wv', 'opus'}
QUALITY_POLICIES = ['best', 'lossless', 'high320']  # policies that filter search results
SOURCE_LABELS = {
    'MiguMusicClient': '咪咕', 'NeteaseMusicClient': '网易云', 'QQMusicClient': 'QQ', 'KuwoMusicClient': '酷我', 'QianqianMusicClient': '千千',
    'KugouMusicClient': '酷狗', 'BilibiliMusicClient': 'B站', 'SodaMusicClient': '汽水', 'QobuzMusicClient': 'Qobuz',
    'SpotifyMusicClient': 'Spotify', 'TIDALMusicClient': 'TIDAL', 'AppleMusicClient': 'Apple', 'DeezerMusicClient': 'Deezer',
    'YouTubeMusicClient': 'YouTube', 'JooxMusicClient': 'JOOX', 'SoundCloudMusicClient': 'SoundCloud',
}
DEFAULT_CONFIG = {
    'site_name': '拾音小站', 'account': 'listener', 'sources': ['MiguMusicClient', 'NeteaseMusicClient', 'QQMusicClient', 'KuwoMusicClient', 'QianqianMusicClient'],
    'search_size_per_source': 5, 'search_threads_per_source': 4, 'download_threads_per_source': 4, 'port': 5001,
    'search_timeout_per_source': 90, 'download_timeout_per_source': 600,
}
LOGIN_ATTEMPT_LIMIT, LOGIN_ATTEMPT_WINDOW = 10, 60.0
SEARCH_JOB_TTL, MAX_SEARCH_JOBS = 30 * 60, 12
MAX_CONCURRENT_SEARCH_JOBS = 3  # shared by keyword search and playlist parsing jobs


'''loadjsonfile'''
def loadjsonfile(path, default):
    try:
        with open(path, 'r', encoding='utf-8') as fp: return json.load(fp)
    except Exception:
        return default


'''savejsonfile'''
def savejsonfile(path, data):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fp: json.dump(data, fp, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


'''AuthStore'''
class AuthStore():
    '''
    In-memory auth state. Secrets are NEVER written to disk: they come from the
    STATION_TOTP_SECRET / STATION_FLASK_SECRET environment variables, and when
    absent an ephemeral secret is generated for this process only (and printed
    to the console so the operator can enroll and persist it). The activation
    flag lives in RAM, so every server start requires one confirmation code.
    '''
    def __init__(self, totp_now=None, env=None):
        env = os.environ if env is None else env
        self.lock = threading.RLock()
        self.totp_now = totp_now
        self.last_timestep = -1
        self._attempts = {}
        self.activated = False
        self.totp_secret = str(env.get('STATION_TOTP_SECRET') or '').strip() or totp_mod.new_secret(20)
        self.totp_secret_from_env = bool(str(env.get('STATION_TOTP_SECRET') or '').strip())
        self.flask_secret = str(env.get('STATION_FLASK_SECRET') or '').strip() or secrets.token_hex(32)
        self.flask_secret_from_env = bool(str(env.get('STATION_FLASK_SECRET') or '').strip())
    '''toomanyattempts'''
    def _toomanyattempts(self, ip):
        now = time.time()
        if len(self._attempts) > 512:  # prune stale entries so the dict cannot grow without bound
            self._attempts = {k: v for k, v in self._attempts.items() if v and now - v[-1] < LOGIN_ATTEMPT_WINDOW}
        recent = [t for t in self._attempts.get(ip, []) if now - t < LOGIN_ATTEMPT_WINDOW]
        recent.append(now)
        self._attempts[ip] = recent
        return len(recent) > LOGIN_ATTEMPT_LIMIT
    '''verifycode'''
    def _verifycode(self, code):
        at = self.totp_now() if self.totp_now is not None else None
        ok, timestep = totp_mod.verify(self.totp_secret, code, window=1, at=at, exclude_timestep=self.last_timestep)
        if ok: self.last_timestep = timestep
        return ok
    '''activate'''
    def activate(self, code, ip=''):
        with self.lock:
            if self.activated: return False, '已激活，请直接登录'
            if ip and self._toomanyattempts(ip): return False, '尝试过于频繁，请一分钟后再试'
            if not self._verifycode(code): return False, '验证码不正确，请确认验证器时间同步后重试'
            self.activated = True
            self._attempts.pop(ip, None)
            return True, ''
    '''login'''
    def login(self, code, ip):
        with self.lock:
            if not self.activated: return False, '站点尚未完成初始化'
            if self._toomanyattempts(ip): return False, '尝试过于频繁，请一分钟后再试'
            if not self._verifycode(code): return False, '验证码不正确'
            self._attempts.pop(ip, None)
            return True, ''


'''ClientManager'''
class ClientManager():
    '''lazily builds one shared musicdl.MusicClient (thread-safe)'''
    def __init__(self, factory):
        self._lock = threading.Lock()
        self._client, self._factory = None, factory
    '''client'''
    def client(self):
        with self._lock:
            if self._client is None: self._client = self._factory()
            return self._client


'''buildmusicclient'''
def buildmusicclient(cfg, download_dir):
    init_cfg = {s: {'search_size_per_source': cfg['search_size_per_source'], 'disable_print': True, 'work_dir': download_dir} for s in cfg['sources']}
    return musicdl_pkg.MusicClient(
        music_sources=list(cfg['sources']), init_music_clients_cfg=init_cfg, output_dir=download_dir,
        clients_threadings={s: cfg['search_threads_per_source'] for s in cfg['sources']}, quality='best', no_open=True,
    )


'''Station'''
class Station():
    '''all server-side state of the webstation (auth, config, cart, search & download jobs)'''
    def __init__(self, instance_dir=None, client_factory=None, totp_now=None, env=None):
        self.instance_dir = os.path.realpath(instance_dir or os.path.join(HERE, 'instance'))
        os.makedirs(self.instance_dir, exist_ok=True)
        self.download_dir = os.path.realpath(os.path.join(self.instance_dir, 'downloads'))
        os.makedirs(self.download_dir, exist_ok=True)
        self.cfg = dict(DEFAULT_CONFIG)
        self.cfg.update(loadjsonfile(os.path.join(self.instance_dir, 'config.json'), {}))
        self.cfg['sources'] = [s for s in self.cfg['sources'] if s in MusicClientBuilder.REGISTERED_MODULES] or list(DEFAULT_CONFIG['sources'])
        savejsonfile(os.path.join(self.instance_dir, 'config.json'), self.cfg)
        self.auth = AuthStore(totp_now=totp_now, env=env)
        self.cart = DownloadCart(cart_file=os.path.join(self.instance_dir, '.cart.json'))
        self.clients = ClientManager(client_factory or (lambda: buildmusicclient(self.cfg, self.download_dir)))
        self.lock = threading.Lock()
        self.jobs, self.dl_jobs = {}, {}
    '''sourcelabel'''
    @staticmethod
    def sourcelabel(source):
        return SOURCE_LABELS.get(source, source[:-len('MusicClient')] if source.endswith('MusicClient') else source)
    '''startsearch'''
    def start_search(self, keyword, sources):
        keyword = str(keyword or '').strip()
        sources = [s for s in (sources or []) if s in self.cfg['sources']]
        if not keyword: return None, '请输入搜索关键词'
        if not sources: return None, '请至少选择一个音源'
        job_id = uuid.uuid4().hex[:12]
        job = {'id': job_id, 'keyword': keyword, 'sources': sources, 'status': 'running', 'started': time.time(),
               'objects': {}, 'items': [], 'errors': {}, 'done': []}
        with self.lock:
            self._gcjobs()
            if sum(1 for j in self.jobs.values() if j['status'] == 'running') >= MAX_CONCURRENT_SEARCH_JOBS:
                return None, '已有 %d 个搜索任务进行中，请稍候' % MAX_CONCURRENT_SEARCH_JOBS
            self.jobs[job_id] = job
        for source in sources:
            threading.Thread(target=self._runsearch, args=(job, source), daemon=True).start()
        threading.Thread(target=self._watchjob, args=(job, self.cfg['search_timeout_per_source'], '搜索超时（%d 秒）'), daemon=True).start()
        return job_id, ''
    '''startplaylist'''
    def start_playlist(self, url):
        '''parse a playlist URL into a job, reusing the search-job pipeline so that batch
        add / quality filter / auto-best all work on playlist tracks unchanged'''
        url = str(url or '').strip()
        if not url: return None, '请输入歌单链接'
        job_id = uuid.uuid4().hex[:12]
        job = {'id': job_id, 'keyword': '歌单解析', 'sources': ['Playlist'], 'status': 'running', 'started': time.time(),
               'objects': {}, 'items': [], 'errors': {}, 'done': [], 'url': url}
        with self.lock:
            self._gcjobs()
            if sum(1 for j in self.jobs.values() if j['status'] == 'running') >= MAX_CONCURRENT_SEARCH_JOBS:
                return None, '已有搜索或歌单任务进行中，请稍候'
            self.jobs[job_id] = job
        threading.Thread(target=self._runplaylist, args=(job,), daemon=True).start()
        threading.Thread(target=self._watchjob, args=(job, 2 * self.cfg['search_timeout_per_source'], '歌单解析超时（%d 秒）'), daemon=True).start()
        return job_id, ''
    '''_runplaylist'''
    def _runplaylist(self, job):
        try:
            client = self.clients.client()
            results = client.parseplaylist(job['url']) if hasattr(client, 'parseplaylist') else []
            with self.lock:
                for si in (results or []):
                    if not isinstance(si, SongInfo) or not si.with_valid_download_url: continue
                    key = 'Playlist#%d' % len(job['objects'])
                    job['objects'][key] = si
                    job['items'].append(self._serialize(si, key))
        except Exception as err:
            with self.lock: job['errors']['Playlist'] = str(err)
        finally:
            with self.lock:
                if 'Playlist' not in job['done']: job['done'].append('Playlist')
                if len(job['done']) >= len(job['sources']): job['status'] = 'done'
    '''_watchjob'''
    def _watchjob(self, job, timeout, message):
        '''per-source watchdog: a hanging platform can never freeze the whole station'''
        time.sleep(timeout)
        with self.lock:
            if job['status'] == 'done': return
            for source in job['sources']:
                if source not in job['done']:
                    job['errors'][source] = message % timeout
                    job['done'].append(source)
            job['status'] = 'done'
    '''_runsearch'''
    def _runsearch(self, job, source):
        try:
            client = self.clients.client().music_clients[source]
            results = client.search(keyword=job['keyword'], num_threadings=self.cfg['search_threads_per_source'])
            with self.lock:
                for si in (results or []):
                    if not isinstance(si, SongInfo) or not si.with_valid_download_url: continue
                    key = '%s#%d' % (source, len(job['objects']))
                    job['objects'][key] = si
                    job['items'].append(self._serialize(si, key))
        except Exception as err:
            with self.lock: job['errors'][source] = str(err)
        finally:
            with self.lock:
                if source not in job['done']: job['done'].append(source)
                if len(job['done']) >= len(job['sources']): job['status'] = 'done'
    '''_serialize'''
    @staticmethod
    def _serialize(si, key):
        level, _, fake = assessquality(si)
        return {
            'key': key, 'song_name': str(si.song_name or '未知曲目'), 'singers': str(si.singers or '未知艺人'), 'album': str(si.album or ''),
            'ext': str(si.ext or '').lstrip('.').lower(), 'file_size': str(si.file_size or ''), 'duration': str(si.duration or ''),
            'quality': formatqualitylabel(si, with_bitrate=False), 'fake': bool(fake), 'level': level, 'source': str(si.source or ''),
        }
    '''jobpayload'''
    def job_payload(self, job_id, policy='best'):
        with self.lock:
            job = self.jobs.get(job_id)
            if job is None: return None
            groups = {}
            for key, si in job['objects'].items(): groups.setdefault(songidentity(si), []).append((key, si))
            best_keys = set()
            for lst in groups.values():
                top = max(qualityscore(pair[1]) for pair in lst)
                best_keys.update(key for key, si in lst if qualityscore(si) == top)
            allowed_keys = None
            if policy in QUALITY_POLICIES[1:]:
                min_rank = QUALITY_FILTER_RANKS[policy]
                allowed_keys = {k for k, si in job['objects'].items() if si.episodes or QUALITY_LEVEL_RANKS.get(assessquality(si)[0], 0) >= min_rank}
            items = []
            for it in job['items']:
                if (allowed_keys is not None) and (it['key'] not in allowed_keys): continue
                it = dict(it)
                it['is_best'] = it['key'] in best_keys
                it['source_label'] = self.sourcelabel(it['source'])
                items.append(it)
            return {
                'id': job['id'], 'keyword': job['keyword'], 'status': job['status'], 'count': len(items),
                'sources': [{'id': s, 'label': self.sourcelabel(s), 'done': s in job['done'], 'error': job['errors'].get(s)} for s in job['sources']],
                'items': items,
            }
    '''_gcjobs'''
    def _gcjobs(self):
        now = time.time()
        for jid in [j for j, job in self.jobs.items() if now - job['started'] > SEARCH_JOB_TTL]: self.jobs.pop(jid, None)
        while len(self.jobs) > MAX_SEARCH_JOBS:
            self.jobs.pop(next(iter(self.jobs)), None)
    '''cartadd'''
    def cart_add(self, job_id, keys, best=False):
        with self.lock:
            job = self.jobs.get(job_id)
            if job is None: return None, '搜索结果已过期，请重新搜索'
            objects = job['objects']
            selected = [objects[k] for k in (keys or []) if k in objects]
        if not selected: return 0, '未选择任何曲目'
        if best:
            upgraded = []
            for si in selected:
                ident = songidentity(si)
                candidates = [o for o in objects.values() if songidentity(o) == ident]
                upgraded.append(max(candidates, key=qualityscore))
            selected = upgraded
        added = self.cart.add(song_infos=selected)
        return added, ''
    '''cartpayload'''
    def cart_payload(self):
        rows = []
        for row in self.cart.summary():
            si, level, _, fake = row['song_info'], *assessquality(row['song_info'])
            rows.append({
                'idx': row['idx'], 'song_name': str(si.song_name or '未知曲目'), 'singers': str(si.singers or '未知艺人'),
                'quality': formatqualitylabel(si, with_bitrate=False), 'fake': bool(fake), 'source_label': self.sourcelabel(str(si.source or '')),
            })
        return {'count': len(rows), 'items': rows}
    '''cartremove'''
    def cart_remove(self, indices):
        return self.cart.remove(indices=[int(i) for i in (indices or []) if str(i).isdigit()])
    '''cartclear'''
    def cart_clear(self):
        return self.cart.clear()
    '''startdownload'''
    def start_download(self):
        items = list(self.cart.items)
        if not items: return None, '队列为空'
        job_id = uuid.uuid4().hex[:12]
        job = {'id': job_id, 'status': 'running', 'total': len(items), 'processed': 0, 'files': [], 'errors': [], 'started': time.time()}
        with self.lock:
            if any(j['status'] == 'running' for j in self.dl_jobs.values()):
                return None, '已有下载任务进行中，请等待完成'  # single-flight: no double download of the same cart
            self.dl_jobs[job_id] = job
        threading.Thread(target=self._rundownload, args=(job,), daemon=True).start()
        threading.Thread(target=self._watchdownload, args=(job, self.cfg['download_timeout_per_source']), daemon=True).start()
        return job_id, ''
    '''_watchdownload'''
    def _watchdownload(self, job, timeout):
        time.sleep(timeout)
        with self.lock:
            if job['status'] == 'done': return
            job['errors'].append('下载超时（%d 秒），已完成的文件保留在音乐库中' % timeout)
            job['status'] = 'done'
    '''_rundownload'''
    def _rundownload(self, job):
        groups, finished = {}, []
        for si in list(self.cart.items): groups.setdefault(str(si.source or ''), []).append(si)
        try:
            client = self.clients.client()
            for source, sis in groups.items():
                try:
                    done = client.music_clients[source].download(song_infos=sis, num_threadings=self.cfg['download_threads_per_source'])
                except Exception as err:
                    done = []
                    with self.lock: job['errors'].append('%s: %s' % (self.sourcelabel(source), err))
                finished.extend([si for si in (done or []) if si.save_path and os.path.isfile(str(si.save_path))])
                with self.lock:
                    job['processed'] += len(sis)
                    for si in finished[len(job['files']):]: job['files'].append(self.fileinfo(str(si.save_path)))
            ok = [si for si in finished if si.with_valid_download_url]
            if ok: self.cart.remove(song_infos=ok)
            with self.lock: job['status'] = 'done'
        except Exception as err:
            with self.lock:
                job['status'] = 'error'
                job['errors'].append(str(err))
    '''fileinfo'''
    def fileinfo(self, path):
        rel = os.path.relpath(path, self.download_dir).replace('\\', '/')
        return {'name': os.path.splitext(os.path.basename(path))[0], 'rel': rel, 'size_mb': round(os.path.getsize(path) / 1048576.0, 1)}
    '''downloadpayload'''
    def download_payload(self, job_id):
        with self.lock:
            job = self.dl_jobs.get(job_id)
            if job is None: return None
            return dict(job, files=list(job['files']), errors=list(job['errors']))
    '''library'''
    def library(self):
        files = []
        for root, _, names in os.walk(self.download_dir):
            for name in names:
                if name.rsplit('.', 1)[-1].lower() not in AUDIO_EXTS: continue
                path = os.path.join(root, name)
                try: st = os.stat(path)
                except OSError: continue
                files.append({'name': os.path.splitext(name)[0], 'rel': os.path.relpath(path, self.download_dir).replace('\\', '/'),
                              'size_mb': round(st.st_size / 1048576.0, 1), 'mtime': int(st.st_mtime)})
        files.sort(key=lambda f: -f['mtime'])
        return {'files': files[:500]}


'''qrcode'''
QR_CACHE = {}


def qrcode_data_uri(content):
    '''PNG data URI of a QR code; None when no QR library is installed'''
    if content in QR_CACHE: return QR_CACHE[content]
    try:
        import segno
        result = segno.make(content, error='m').png_data_uri(scale=6)
    except Exception:
        try:
            import qrcode
            import io
            buf = io.BytesIO()
            qrcode.make(content).save(buf, format='PNG')
            result = 'data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode('ascii')
        except Exception:
            result = None
    QR_CACHE[content] = result
    return result


'''createapp'''
def create_app(station=None):
    station = station if station is not None else Station()
    app = Flask('webstation', static_folder=os.path.join(HERE, 'static'), template_folder=os.path.join(HERE, 'templates'))
    app.secret_key = station.auth.flask_secret
    app.config.update(
        PERMANENT_SESSION_LIFETIME=timedelta(days=7), SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax',
        MAX_CONTENT_LENGTH=1024 * 1024, JSON_AS_ASCII=False,
    )

    '''securityheaders'''
    @app.after_request
    def securityheaders(resp):
        resp.headers.setdefault('X-Content-Type-Options', 'nosniff')
        resp.headers.setdefault('X-Frame-Options', 'DENY')
        resp.headers.setdefault('Referrer-Policy', 'no-referrer')
        resp.headers.setdefault('Content-Security-Policy', "default-src 'self'; img-src 'self' data:; media-src 'self'; style-src 'self'; script-src 'self'; connect-src 'self'")
        return resp

    '''loginrequiredpage'''
    def loginrequiredpage(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            if not station.auth.activated: return redirect(url_for('setup'))
            if not session.get('authed'): return redirect(url_for('login'))
            return fn(*args, **kwargs)
        return wrapper

    '''loginrequiredapi'''
    def loginrequiredapi(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            if not station.auth.activated: return jsonify({'error': 'unauthorized'}), 401
            if not session.get('authed'): return jsonify({'error': 'unauthorized'}), 401
            return fn(*args, **kwargs)
        return wrapper

    '''setup'''
    @app.route('/setup', methods=['GET', 'POST'])
    def setup():
        '''provisioning shows the TOTP secret, so it is served to loopback clients only:
        this keeps the secret off the network for the current single-machine deployment'''
        if (request.remote_addr or '') not in ('127.0.0.1', '::1'): abort(403)
        if station.auth.activated: return redirect(url_for('login'))
        secret, issuer, account = station.auth.totp_secret, station.cfg['site_name'], station.cfg['account']
        uri = totp_mod.otpauth_uri(secret, account, issuer)
        error = ''
        if request.method == 'POST':
            ip = (request.remote_addr or 'unknown')
            ok, error = station.auth.activate(request.form.get('code', ''), ip)
            if ok:
                session.clear(); session['authed'] = True; session.permanent = True
                return redirect(url_for('index'))
        spaced = ' '.join(secret[i:i + 4] for i in range(0, len(secret), 4))
        return render_template('setup.html', site_name=issuer, secret=secret, spaced_secret=spaced, uri=uri,
                               qr=qrcode_data_uri(uri), account=account, error=error)

    '''login'''
    @app.route('/login', methods=['GET', 'POST'])
    def login():
        if not station.auth.activated: return redirect(url_for('setup'))
        if session.get('authed'): return redirect(url_for('index'))
        error = ''
        if request.method == 'POST':
            ip = (request.remote_addr or 'unknown')
            ok, error = station.auth.login(request.form.get('code', ''), ip)
            if ok:
                session.clear(); session['authed'] = True; session.permanent = True
                return redirect(url_for('index'))
        return render_template('login.html', site_name=station.cfg['site_name'], error=error)

    '''logout'''
    @app.route('/logout')
    def logout():
        session.clear()
        return redirect(url_for('login'))

    '''index'''
    @app.route('/')
    @loginrequiredpage
    def index():
        return render_template('index.html', site_name=station.cfg['site_name'],
                               sources=[{'id': s, 'label': Station.sourcelabel(s)} for s in station.cfg['sources']])

    '''apisearch'''
    @app.route('/api/search', methods=['POST'])
    @loginrequiredapi
    def apisearch():
        data = request.get_json(force=True, silent=True) or {}
        job_id, error = station.start_search(data.get('keyword'), data.get('sources'))
        if job_id is None: return jsonify({'error': error}), 400
        return jsonify({'job_id': job_id})

    '''apisearchjob'''
    @app.route('/api/search/<job_id>')
    @loginrequiredapi
    def apisearchjob(job_id):
        policy = request.args.get('policy', 'best')
        if policy not in QUALITY_POLICIES: policy = 'best'
        payload = station.job_payload(job_id, policy=policy)
        if payload is None: return jsonify({'error': '任务不存在或已过期'}), 404
        return jsonify(payload)

    '''apiplaylist'''
    @app.route('/api/playlist', methods=['POST'])
    @loginrequiredapi
    def apiplaylist():
        data = request.get_json(force=True, silent=True) or {}
        job_id, error = station.start_playlist(data.get('url'))
        if job_id is None: return jsonify({'error': error}), 400
        return jsonify({'job_id': job_id})

    '''apicartadd'''
    @app.route('/api/cart/add', methods=['POST'])
    @loginrequiredapi
    def apicartadd():
        data = request.get_json(force=True, silent=True) or {}
        added, error = station.cart_add(data.get('job_id'), data.get('keys'), bool(data.get('best')))
        if added is None: return jsonify({'error': error}), 404
        return jsonify({'added': added, 'error': error, 'count': len(station.cart)})

    '''apicart'''
    @app.route('/api/cart')
    @loginrequiredapi
    def apicart():
        return jsonify(station.cart_payload())

    '''apicartremove'''
    @app.route('/api/cart/remove', methods=['POST'])
    @loginrequiredapi
    def apicartremove():
        data = request.get_json(force=True, silent=True) or {}
        return jsonify({'removed': station.cart_remove(data.get('indices')), 'count': len(station.cart)})

    '''apicartclear'''
    @app.route('/api/cart/clear', methods=['POST'])
    @loginrequiredapi
    def apicartclear():
        return jsonify({'removed': station.cart_clear(), 'count': len(station.cart)})

    '''apicartdownload'''
    @app.route('/api/cart/download', methods=['POST'])
    @loginrequiredapi
    def apicartdownload():
        job_id, error = station.start_download()
        if job_id is None: return jsonify({'error': error}), 400
        return jsonify({'job_id': job_id})

    '''apidownloadjob'''
    @app.route('/api/download/<job_id>')
    @loginrequiredapi
    def apidownloadjob(job_id):
        payload = station.download_payload(job_id)
        if payload is None: return jsonify({'error': '任务不存在'}), 404
        return jsonify(payload)

    '''apilibrary'''
    @app.route('/api/library')
    @loginrequiredapi
    def apilibrary():
        return jsonify(station.library())

    '''file'''
    @app.route('/file/<path:rel>')
    @loginrequiredapi
    def file(rel):
        return send_from_directory(station.download_dir, rel, conditional=True, as_attachment=request.args.get('dl') == '1')

    '''classicctx'''
    def classicctx(active):
        return {'site_name': station.cfg['site_name'], 'cart_count': len(station.cart), 'active': active,
                'sources': [{'id': s, 'label': Station.sourcelabel(s)} for s in station.cfg['sources']]}

    '''classic'''
    @app.route('/classic')
    @loginrequiredpage
    def classic():
        '''no-JavaScript fallback: plain forms + server-rendered pages + meta-refresh polling'''
        return render_template('classic_search.html', job=None, error=None, **classicctx('search'))

    '''classicsearch'''
    @app.route('/classic/search', methods=['POST'])
    @loginrequiredpage
    def classicsearch():
        job_id, error = station.start_search(request.form.get('keyword', ''), request.form.getlist('sources'))
        if job_id is None:
            return render_template('classic_search.html', job=None, error=error, **classicctx('search'))
        return redirect(url_for('classicsearchjob', job_id=job_id))

    '''classicsearchjob'''
    @app.route('/classic/search/<job_id>')
    @loginrequiredpage
    def classicsearchjob(job_id):
        payload = station.job_payload(job_id)
        if payload is None: return redirect(url_for('classic'))
        return render_template('classic_search.html', job=payload, error=None, **classicctx('search'))

    '''classiccartadd'''
    @app.route('/classic/cart/add', methods=['POST'])
    @loginrequiredpage
    def classiccartadd():
        job_id = request.form.get('job_id', '')
        if request.form.get('all'):
            payload = station.job_payload(job_id) or {'items': []}
            keys = [it['key'] for it in payload['items']]
        else:
            keys = [request.form.get('key', '')]
        station.cart_add(job_id, keys, best=True)  # classic flow always auto-picks the best version
        return redirect(url_for('classicqueue'))

    '''classicqueue'''
    @app.route('/classic/queue')
    @loginrequiredpage
    def classicqueue():
        dljob = station.download_payload(request.args.get('dl', '')) if request.args.get('dl') else None
        return render_template('classic_queue.html', cart=station.cart_payload(), dljob=dljob, **classicctx('queue'))

    '''classiccartremove'''
    @app.route('/classic/cart/remove', methods=['POST'])
    @loginrequiredpage
    def classiccartremove():
        station.cart_remove([request.form.get('idx', '')])
        return redirect(url_for('classicqueue'))

    '''classiccartclear'''
    @app.route('/classic/cart/clear', methods=['POST'])
    @loginrequiredpage
    def classiccartclear():
        station.cart_clear()
        return redirect(url_for('classicqueue'))

    '''classiccartdownload'''
    @app.route('/classic/cart/download', methods=['POST'])
    @loginrequiredpage
    def classiccartdownload():
        job_id, error = station.start_download()
        if job_id is None: return redirect(url_for('classicqueue'))
        return redirect(url_for('classicqueue', dl=job_id))

    '''classiclibrary'''
    @app.route('/classic/library')
    @loginrequiredpage
    def classiclibrary():
        return render_template('classic_library.html', files=station.library()['files'], **classicctx('library'))

    app.station = station
    return app


'''main'''
if __name__ == '__main__':
    station = Station()
    app = create_app(station)
    port = int(os.environ.get('PORT', station.cfg.get('port', 5001)))
    print('\n  %s running at http://127.0.0.1:%d' % (station.cfg['site_name'], port))
    if not station.auth.activated:
        uri = totp_mod.otpauth_uri(station.auth.totp_secret, station.cfg['account'], station.cfg['site_name'])
        print('  first visit opens the Authenticator provisioning page (loopback only)')
        print('  TOTP secret: %s' % station.auth.totp_secret)
        print('  otpauth URI: %s' % uri)
        try:
            import segno
            segno.make(uri, error='m').terminal(compact=True)
        except Exception:
            pass
        if not station.auth.totp_secret_from_env:
            print('  NOTE: STATION_TOTP_SECRET is not set, this secret is EPHEMERAL and changes on restart.')
            print('        keep it by relaunching with:  set STATION_TOTP_SECRET=%s' % station.auth.totp_secret)
        if not station.auth.flask_secret_from_env:
            print('  NOTE: STATION_FLASK_SECRET is not set, login sessions will not survive restarts.')
    print('')
    app.run(host='127.0.0.1', port=port, threaded=True)
