'''
Function:
    Implementation of MusicClient (Tunefetch)
Author:
    Zhenchao Jin (original musicdl), tunefetch contributors (derivative work)
WeChat Official Account (微信公众号):
    Charles的皮卡丘
License:
    PolyForm-Noncommercial-1.0.0 (inherited from musicdl, non-commercial use only)
'''
from __future__ import annotations
import os
import sys
import copy
import click
import json_repair
from pathlib import Path
from threading import Lock
from itertools import chain
from contextlib import suppress
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from rich.progress import Progress, TextColumn, BarColumn, TimeRemainingColumn, MofNCompleteColumn
if __name__ == '__main__':
    from __init__ import __version__, __upstream_version__, __title__
    from modules import BuildMusicClient, LoggerHandle, MusicClientBuilder, SongInfo, BaseMusicClient, DownloadCart, IOUtils, smarttrunctable, colorize, printfullline, cursorpickintable, assessquality, qualityscore, songidentity, formatqualitylabel, stripprefix, stripsuffix, QUALITY_LEVEL_COLORS, QUALITY_LEVEL_RANKS, QUALITY_FILTER_RANKS, LOSSLESS_EXTENSIONS
else:
    from .__init__ import __version__, __upstream_version__, __title__
    from .modules import BuildMusicClient, LoggerHandle, MusicClientBuilder, SongInfo, BaseMusicClient, DownloadCart, IOUtils, smarttrunctable, colorize, printfullline, cursorpickintable, assessquality, qualityscore, songidentity, formatqualitylabel, stripprefix, stripsuffix, QUALITY_LEVEL_COLORS, QUALITY_LEVEL_RANKS, QUALITY_FILTER_RANKS, LOSSLESS_EXTENSIONS


'''settings'''
BASIC_INFO = '''Function: Tunefetch v%s
Forked from musicdl v%s by Zhenchao Jin (https://github.com/CharlesPikachu/musicdl, PolyForm Noncommercial License, non-commercial use only)
Instructions:
    Enter r: reinitialize the program (i.e., return to the main menu)
    Enter q: exit the program
    Directly type keywords to search for songs
    Commands:
        cart: manage the download cart (download all / remove selected / clear)
        playlist <url>: parse a playlist URL and batch add its tracks into the cart
        dir <path>: set download directory ("music" resolves to the system Music library)
        quality <policy>: set quality policy (best / lossless / high320 / standard)
    Select songs to download:
        Use ↑/↓ to move the cursor within the table
        Press <space> to toggle selection, a to select all, i to invert selection
        Press <enter> to confirm, Esc or q to cancel
    After selection, press <enter> to download now or c to add songs into the cart
Music Files Save Path:
    %s (root dir is the current directory if using relative path)
Quality Policy:
    %s'''
DEFAULT_MUSIC_SOURCES = ['MiguMusicClient', 'NeteaseMusicClient', 'QQMusicClient', 'KuwoMusicClient', 'QianqianMusicClient']
VALID_QUALITY_POLICIES = {'best', 'lossless', 'high320', 'standard'}
DEFAULT_OUTPUT_DIR = 'tunefetch_outputs'


'''MusicClient'''
class MusicClient():
    LOSSLESS_QUALITY_DEFINITIONS = LOSSLESS_EXTENSIONS
    def __init__(self, music_sources: list = [], init_music_clients_cfg: dict = {}, clients_threadings: dict = {}, requests_overrides: dict = {}, search_rules: dict = {}, output_dir: str = None, quality: str = 'best', no_open: bool = False):
        # prepare and assert
        music_sources = [music_sources] if isinstance(music_sources, str) else music_sources
        assert isinstance(music_sources, Iterable) and isinstance(init_music_clients_cfg, dict) and isinstance(clients_threadings, dict) and isinstance(requests_overrides, dict) and isinstance(search_rules, dict)
        assert quality in VALID_QUALITY_POLICIES, f'"quality" should be in {sorted(VALID_QUALITY_POLICIES)}'
        music_sources, init_music_clients_cfg, clients_threadings, requests_overrides, search_rules = copy.deepcopy(music_sources), copy.deepcopy(init_music_clients_cfg), copy.deepcopy(clients_threadings), copy.deepcopy(requests_overrides), copy.deepcopy(search_rules)
        # set attributes
        self.output_dir = self.resolveoutputdir(output_dir)
        self.quality_policy = quality
        self.no_open = bool(no_open)
        self.work_dirs = {}
        self.search_rules = search_rules
        self.clients_threadings = clients_threadings
        self.requests_overrides = requests_overrides
        self.music_sources = list(set(music_sources if music_sources else DEFAULT_MUSIC_SOURCES))
        # init
        self.logger_handle = LoggerHandle(); self.music_clients: dict[str, BaseMusicClient] = dict()
        for music_source in self.music_sources:
            if music_source not in MusicClientBuilder.REGISTERED_MODULES.keys(): continue
            init_music_client_cfg = {
                'search_size_per_source': 5, 'auto_set_proxies': False, 'random_update_ua': False, 'max_retries': 3, 'maintain_session': False, 'logger_handle': self.logger_handle, 'disable_print': True, 'work_dir': self.output_dir, 'default_search_cookies': {}, 'default_download_cookies': {}, 
                'default_parse_cookies': {}, 'type': music_source, 'search_size_per_page': 10, 'strict_limit_search_size_per_page': True, 'quark_parser_config': {}, 'freeproxy_settings': None, 'enable_download_curl_cffi': False, 'enable_parse_curl_cffi': False, 'enable_search_curl_cffi': False,
            }
            if music_source in {'GDStudioMusicClient', 'XimalayaMusicClient', 'LizhiMusicClient', 'QingtingMusicClient', 'LRTSMusicClient'}: init_music_client_cfg['search_size_per_source'] = 3
            init_music_client_cfg.update(init_music_clients_cfg.get(music_source, {}))
            self.music_clients[music_source] = BuildMusicClient(module_cfg=init_music_client_cfg)
            self.work_dirs[music_source] = init_music_client_cfg['work_dir']
            if music_source not in self.clients_threadings: self.clients_threadings[music_source] = 5 if music_source not in {'GDStudioMusicClient'} else 10
            if music_source not in self.requests_overrides: self.requests_overrides[music_source] = {}
            if music_source not in self.search_rules: self.search_rules[music_source] = {}
        assert self.music_clients, f'Invalid "music_sources", elements in "music_sources" should be in ({", ".join(MusicClientBuilder.REGISTERED_MODULES.keys())})'
        # persistent batch download cart
        self.cart = DownloadCart(cart_file=os.path.join(self.output_dir, '.cart.json'))
    '''resolveoutputdir'''
    @staticmethod
    def resolveoutputdir(path: str = None) -> str:
        '''resolve the download root dir; "music" resolves to the system Music library'''
        if not path or not str(path).strip(): return DEFAULT_OUTPUT_DIR
        if str(path).strip().lower() == 'music': return str(Path.home() / 'Music')
        return str(path)
    '''printbasicinfo'''
    def printbasicinfo(self):
        printfullline(ch='-')
        print(BASIC_INFO % (__version__, __upstream_version__, ', '.join([f'"{v} for {k}"' for k, v in self.work_dirs.items()]), self.quality_policy))
        printfullline(ch='-')
    '''filtersearchresults'''
    def filtersearchresults(self, search_results: dict[str, list[SongInfo]]) -> dict[str, list[SongInfo]]:
        '''apply the quality policy on search results; episodes parents are always kept'''
        if self.quality_policy not in {'lossless', 'high320'}: return search_results
        min_rank = QUALITY_FILTER_RANKS[self.quality_policy]
        filtered_search_results = {}
        for source, per_search_results in (search_results or {}).items():
            filtered_search_results[source] = [si for si in per_search_results if si is not None and (si.episodes or QUALITY_LEVEL_RANKS.get(assessquality(si)[0], 0) >= min_rank)]
        return filtered_search_results
    '''printandselectsearchresults'''
    def printandselectsearchresults(self, search_results: dict[str, list[SongInfo]]) -> list[SongInfo]:
        print_titles, print_items, song_infos, row_ids, song_info_pointer = ['ID', 'Singers', 'Songname', 'Quality', 'Filesize', 'Duration', 'Album', 'Source'], [], {}, [], 0
        for _, per_search_results in search_results.items():
            for search_result in per_search_results:
                song_info_pointer += 1; song_infos[str(song_info_pointer)] = search_result; row_ids.append(str(song_info_pointer))
                quality_label, quality_level, is_fake_lossless = formatqualitylabel(search_result), assessquality(search_result)[0], assessquality(search_result)[2]
                quality_color = 'red' if is_fake_lossless else QUALITY_LEVEL_COLORS.get(quality_level)
                print_items.append([
                    colorize(str(song_info_pointer), 'number'), colorize(str(search_result.singers)[:12] + '...' if len(str(search_result.singers)) > 15 else str(search_result.singers), 'singer'), str(search_result.song_name), 
                    colorize(quality_label, quality_color) if quality_color else quality_label, str(search_result.file_size) if search_result.ext not in MusicClient.LOSSLESS_QUALITY_DEFINITIONS else colorize(str(search_result.file_size), 'flac'), str(search_result.duration), str(search_result.album),
                    colorize('|'.join([str(s).upper() for s in [stripsuffix(str(search_result.source), 'MusicClient'), search_result.root_source] if s]), 'highlight'),
                ])
        if not print_items: self.logger_handle.warning('No songs found from %s' % ', '.join(self.music_sources)); return []
        print(smarttrunctable(headers=print_titles, rows=print_items, no_trunc_cols=[0, 1, 3, 4, 7]))
        picked_ids = cursorpickintable(print_titles, print_items, row_ids, no_trunc_cols=[0, 1, 3, 4, 7])
        selected_rows = [id2row[i] for i in picked_ids if i in (id2row := dict(zip(row_ids, print_items)))]
        print("\nNo songs selected.\n") if not selected_rows else (print("\nSelected songs:\n"), print(smarttrunctable(headers=print_titles, rows=selected_rows, no_trunc_cols=[0, 1, 3, 4, 7])))
        return [song_infos[i] for i in picked_ids if i in song_infos]
    '''replaceswithbest'''
    def replaceswithbest(self, selected_song_infos: list[SongInfo], search_results: dict[str, list[SongInfo]]) -> list[SongInfo]:
        '''under the "best" policy, replace each selected song with the best-quality match found across all sources'''
        if self.quality_policy != 'best': return selected_song_infos
        best_map: dict[tuple, SongInfo] = {}
        for si in list(chain.from_iterable((search_results or {}).values())):
            key = songidentity(si)
            if key not in best_map or qualityscore(si) > qualityscore(best_map[key]): best_map[key] = si
        replaced_song_infos, replaced_count = [], 0
        for si in selected_song_infos:
            best_si = best_map.get(songidentity(si))
            if best_si is not None and best_si is not si and qualityscore(best_si) > qualityscore(si):
                replaced_count += 1; replaced_song_infos.append(best_si)
                self.logger_handle.info(f'Best-quality pick >>> {si.song_name}: {stripsuffix(str(si.source), "MusicClient")}/{formatqualitylabel(si)} -> {stripsuffix(str(best_si.source), "MusicClient")}/{formatqualitylabel(best_si)}')
            else: replaced_song_infos.append(si)
        if replaced_count: self.logger_handle.info(f'Best-quality pick >>> {replaced_count} song(s) upgraded across sources')
        return replaced_song_infos
    '''expandepisodes'''
    def expandepisodes(self, selected_song_infos: list[SongInfo]) -> list[SongInfo]:
        '''expand FM-style song infos with episodes into per-episode selections'''
        final_selected_song_infos: list[SongInfo] = []
        for song_info in selected_song_infos:
            final_selected_song_infos.extend(self.printandselectsearchresults({song_info.source: song_info.episodes})) if song_info.episodes else final_selected_song_infos.append(song_info)
        return final_selected_song_infos
    '''startcmdui'''
    def startcmdui(self):
        while True:
            self.printbasicinfo()
            user_input = self.processinputs('Enter keywords to search for songs, or a command (cart / playlist <url> / dir <path> / quality <policy>): ')
            stripped_input = user_input.strip(); lower_input = stripped_input.lower()
            if lower_input == 'cart': self.managecart()
            elif lower_input.startswith('playlist'): self.collectplaylist(url=stripped_input.split(None, 1)[1] if len(stripped_input.split(None, 1)) > 1 else self.processinputs('Please enter the playlist URL: '))
            elif lower_input.startswith('dir'): self.setoutputdir(output_dir=stripped_input.split(None, 1)[1] if len(stripped_input.split(None, 1)) > 1 else self.processinputs('Please enter the download directory ("music" for the system Music library): '))
            elif lower_input.startswith('quality'): self.setqualitypolicy(policy=stripped_input.split(None, 1)[1] if len(stripped_input.split(None, 1)) > 1 else self.processinputs(f'Please enter quality policy {sorted(VALID_QUALITY_POLICIES)}: '))
            else: self.searchandselect(keyword=stripped_input)
    '''searchandselect'''
    def searchandselect(self, keyword: str):
        '''search, filter by quality policy, let the user pick songs, then download or add to cart'''
        search_results = self.filtersearchresults(search_results=self.search(keyword=keyword))
        selected_song_infos = self.expandepisodes(selected_song_infos=self.printandselectsearchresults(search_results=search_results))
        selected_song_infos = self.replaceswithbest(selected_song_infos=selected_song_infos, search_results=search_results)
        if not selected_song_infos: return
        action = input('\nPress <enter> to download now, c to add to the download cart, q to cancel: ').strip().lower()
        if action == 'q': return
        if action == 'c':
            added_count = self.cart.add(song_infos=selected_song_infos); print(f'{added_count} song(s) added to the cart, {len(self.cart)} in total. Type "cart" to manage.\n'); return
        downloaded_song_infos = self.download(song_infos=selected_song_infos)
        self.maybeopendir(downloaded_song_infos=downloaded_song_infos)
    '''collectplaylist'''
    def collectplaylist(self, url: str):
        '''parse a playlist URL and batch add its tracks into the download cart'''
        song_infos = self.parseplaylist(playlist_url=url)
        if not song_infos: self.logger_handle.warning('No tracks parsed from the playlist URL %s' % url); return
        selected_song_infos = self.expandepisodes(selected_song_infos=self.printandselectsearchresults(search_results={'Playlist': song_infos}))
        if not selected_song_infos: return
        added_count = self.cart.add(song_infos=selected_song_infos)
        print(f'{added_count} playlist track(s) added to the cart, {len(self.cart)} in total. Type "cart" to manage.\n')
    '''managecart'''
    def managecart(self):
        '''interactive cart management: download all / remove selected / clear'''
        if not len(self.cart): print('\nThe download cart is empty.\n'); return
        print_titles, print_items, row_ids = ['ID', 'Singers', 'Songname', 'Quality', 'Source'], [], []
        for row in self.cart.summary():
            song_info = row['song_info']; row_ids.append(str(row['idx']))
            quality_label, quality_level, is_fake_lossless = formatqualitylabel(song_info), assessquality(song_info)[0], assessquality(song_info)[2]
            quality_color = 'red' if is_fake_lossless else QUALITY_LEVEL_COLORS.get(quality_level)
            print_items.append([colorize(str(row['idx']), 'number'), str(song_info.singers), str(song_info.song_name), colorize(quality_label, quality_color) if quality_color else quality_label, colorize(stripsuffix(str(song_info.source), 'MusicClient'), 'highlight')])
        print('\nDownload cart:\n%s\n' % smarttrunctable(headers=print_titles, rows=print_items, no_trunc_cols=[0, 1, 3, 4]))
        action = input('Press <enter> to download all cart songs, r to remove selected, c to clear the cart, q to go back: ').strip().lower()
        if action == 'q': return
        if action == 'c': print(f'{self.cart.clear()} song(s) removed, cart is now empty.\n'); return
        if action == 'r':
            picked_ids = cursorpickintable(print_titles, print_items, row_ids, no_trunc_cols=[0, 1, 3, 4])
            removed_count = self.cart.remove(indices=[int(idx) for idx in picked_ids if str(idx).isdigit()])
            print(f'{removed_count} song(s) removed from the cart, {len(self.cart)} left.\n'); return
        downloaded_song_infos = self.download(song_infos=list(self.cart.items))
        finished_song_infos = [si for si in downloaded_song_infos if si.with_valid_download_url]
        removed_count = self.cart.remove(song_infos=finished_song_infos) if finished_song_infos else 0
        print(f'{removed_count} downloaded song(s) removed from the cart, {len(self.cart)} left.\n')
        self.maybeopendir(downloaded_song_infos=downloaded_song_infos)
    '''maybeopendir'''
    def maybeopendir(self, downloaded_song_infos: list[SongInfo]):
        '''after an interactive download, offer to open the download folder in the OS file manager'''
        download_dirs = []
        for song_info in downloaded_song_infos or []:
            download_dir = os.path.dirname(str(song_info.save_path or ''))
            if download_dir and download_dir not in download_dirs: download_dirs.append(download_dir)
        if not download_dirs: return
        print('Downloaded files are saved in: %s' % ', '.join(download_dirs))
        if self.no_open: return
        if input('Open the download folder? (y/N): ').strip().lower() in {'y', 'yes'}:
            for download_dir in download_dirs: IOUtils.opendir(path=download_dir)
    '''setoutputdir'''
    def setoutputdir(self, output_dir: str):
        '''change the download root directory at runtime and migrate the cart'''
        resolved_output_dir = self.resolveoutputdir(output_dir)
        IOUtils.touchdir(directory=resolved_output_dir)
        self.output_dir = resolved_output_dir
        for music_source, music_client in self.music_clients.items():
            music_client.work_dir = resolved_output_dir; self.work_dirs[music_source] = resolved_output_dir
        self.cart.cart_file = os.path.join(resolved_output_dir, '.cart.json'); self.cart.save()
        print(f'Download directory set to "{resolved_output_dir}" (cart migrated).\n')
    '''setqualitypolicy'''
    def setqualitypolicy(self, policy: str):
        '''change the quality policy at runtime'''
        policy = str(policy or '').strip().lower()
        if policy not in VALID_QUALITY_POLICIES: self.logger_handle.error(f'Invalid quality policy "{policy}", should be in {sorted(VALID_QUALITY_POLICIES)}'); return
        self.quality_policy = policy
        print(f'Quality policy set to "{policy}".\n')
    '''search'''
    def search(self, keyword) -> dict[str, list[SongInfo]]:
        self.logger_handle.info(f'Searching {colorize(keyword, "highlight")} From {colorize("|".join(self.music_sources), "highlight")}')
        max_workers, main_progress_lock = min(len(self.music_sources), 10), Lock()
        with Progress(TextColumn("{task.description}"), BarColumn(bar_width=None), MofNCompleteColumn(), TimeRemainingColumn(), refresh_per_second=10) as main_process_context:
            main_progress_id = main_process_context.add_task(f"Search From Sources >>> Completed (0/0) Search URLs", total=0)
            def search_func(ms):
                try: return ms, self.music_clients[ms].search(keyword=keyword, num_threadings=self.clients_threadings[ms], request_overrides=self.requests_overrides[ms], rule=self.search_rules[ms], main_process_context=main_process_context, main_progress_id=main_progress_id, main_progress_lock=main_progress_lock)
                except Exception as err: self.logger_handle.error(f'MusicClient.{ms}.search >>> {keyword} (Error: {err})'); return ms, []
            with ThreadPoolExecutor(max_workers=max_workers) as ex: return dict(ex.map(search_func, self.music_sources))
    '''download'''
    def download(self, song_infos: list[dict[SongInfo]] | dict[str, list[SongInfo]]) -> list[SongInfo]:
        classified_song_infos: dict[str, list[SongInfo]] = {}; downloaded_song_infos: list[SongInfo] = []
        song_infos: list[SongInfo] = song_infos if isinstance(song_infos, list) else list(chain.from_iterable(song_infos.values()))
        for song_info in song_infos: classified_song_infos.setdefault(song_info.source, []).append(song_info)
        for source, source_song_infos in classified_song_infos.items():
            downloaded_song_infos.extend(self.music_clients[source].download(song_infos=source_song_infos, num_threadings=self.clients_threadings[source], request_overrides=self.requests_overrides[source]))
        return downloaded_song_infos
    '''parseplaylist'''
    def parseplaylist(self, playlist_url: str) -> list[SongInfo]:
        song_infos: list[SongInfo] = []
        for source in list(self.music_clients.keys()):
            with suppress(Exception): song_infos = self.music_clients[source].parseplaylist(playlist_url, request_overrides=self.requests_overrides[source])
            if len(song_infos := song_infos or []) > 0: break
        return (song_infos or [])
    '''processinputs'''
    def processinputs(self, input_tip='', prefix: str = '\n'):
        # accept user inputs
        user_input = input(prefix + input_tip)
        # quit
        if user_input.lower() == 'q': self.logger_handle.info('Goodbye — thanks for using tunefetch; come back anytime!'); sys.exit()
        # restart
        elif user_input.lower() == 'r': self.startcmdui()
        # common inputs
        else: return user_input
    '''str'''
    def __str__(self):
        return f'Welcome to use {__title__} v{__version__}!\nForked from musicdl v{__upstream_version__} (https://github.com/CharlesPikachu/musicdl) under the PolyForm Noncommercial License.'


'''MusicClientCMD'''
@click.command(name='tunefetch')
@click.version_option(version=__version__, prog_name='tunefetch')
@click.option('-k', '--keyword', default=None, help='The keywords for the music search. If left empty, an interactive terminal will open automatically.', type=str, show_default=True)
@click.option('-p', '--playlist-url', '--playlist_url', default=None, help='Given a playlist URL, e.g., "https://music.163.com/#/playlist?id=7583298906", tunefetch automatically parses the playlist and adds/downloads all tracks in it.', type=str, show_default=True)
@click.option('-m', '--music-sources', '--music_sources', default=','.join(DEFAULT_MUSIC_SOURCES), help='The music search and download sources.', type=str, show_default=True)
@click.option('-i', '--init-music-clients-cfg', '--init_music_clients_cfg', default=None, help='Config such as `work_dir` for each music client as a JSON string.', type=str, show_default=True)
@click.option('-r', '--requests-overrides', '--requests_overrides', default=None, help='Requests.get / Requests.post kwargs such as `headers` and `proxies` for each music client as a JSON string.', type=str, show_default=True)
@click.option('-c', '--clients-threadings', '--clients_threadings', default=None, help='Number of threads used for each music client as a JSON string.', type=str, show_default=True)
@click.option('-s', '--search-rules', '--search_rules', default=None, help='Search rules for each music client as a JSON string.', type=str, show_default=True)
@click.option('-o', '--output', default=None, help='Download directory. Use "music" to resolve to the system Music library. Defaults to "tunefetch_outputs".', type=str, show_default=True)
@click.option('-q', '--quality', default='best', type=click.Choice(sorted(VALID_QUALITY_POLICIES)), help='Quality policy: best auto-picks the highest-quality version across sources.', show_default=True)
@click.option('--to-cart', 'to_cart', is_flag=True, default=False, help='Add selected / playlist tracks into the download cart instead of downloading immediately.', show_default=True)
@click.option('--no-open', 'no_open', is_flag=True, default=False, help='Never offer to open the download folder after downloading.', show_default=True)
def MusicClientCMD(keyword: str, playlist_url: str, music_sources: str, init_music_clients_cfg: str, requests_overrides: str, clients_threadings: str, search_rules: str, output: str, quality: str, to_cart: bool, no_open: bool):
    # parse playlist url
    assert keyword is None or playlist_url is None, '"playlist_url" and "keyword" could not be set simultaneously'
    # load json string
    safe_load_func = lambda s: (json_repair.loads(s) or {}) if s else {}
    init_music_clients_cfg = safe_load_func(init_music_clients_cfg); requests_overrides = safe_load_func(requests_overrides)
    clients_threadings = safe_load_func(clients_threadings); search_rules = safe_load_func(search_rules)
    # instance music client
    music_sources = [ms.strip() for ms in music_sources.replace(' ', '').split(',') if ms.strip()]
    music_client = MusicClient(music_sources=music_sources, init_music_clients_cfg=init_music_clients_cfg, clients_threadings=clients_threadings, requests_overrides=requests_overrides, search_rules=search_rules, output_dir=output, quality=quality, no_open=no_open)
    # switch according to keyword and playlist_url
    if (keyword is None) and (playlist_url is None): music_client.startcmdui()
    elif playlist_url is not None:
        print(music_client); playlist_song_infos = music_client.parseplaylist(playlist_url)
        if to_cart:
            added_count = music_client.cart.add(song_infos=playlist_song_infos)
            print(f'{added_count} playlist track(s) added to the cart, saved in "{music_client.cart.cart_file}". Download them later via the interactive terminal (command: cart).')
        else:
            downloaded_song_infos = music_client.download(song_infos=playlist_song_infos)
            print('Downloaded files are saved in: %s' % ', '.join(sorted({os.path.dirname(str(si.save_path)) for si in downloaded_song_infos if si.save_path})))
    else:
        print(music_client); search_results = music_client.filtersearchresults(search_results=music_client.search(keyword=keyword))
        selected_song_infos = music_client.expandepisodes(selected_song_infos=music_client.printandselectsearchresults(search_results=search_results))
        selected_song_infos = music_client.replaceswithbest(selected_song_infos=selected_song_infos, search_results=search_results)
        if to_cart:
            added_count = music_client.cart.add(song_infos=selected_song_infos)
            print(f'{added_count} song(s) added to the cart, saved in "{music_client.cart.cart_file}". Download them later via the interactive terminal (command: cart).')
        else:
            downloaded_song_infos = music_client.download(song_infos=selected_song_infos)
            print('Downloaded files are saved in: %s' % ', '.join(sorted({os.path.dirname(str(si.save_path)) for si in downloaded_song_infos if si.save_path})))


'''tests'''
if __name__ == '__main__':
    music_client = MusicClient()
    music_client.startcmdui()
