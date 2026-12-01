'''
Function:
    Implementation of the batch download cart (queue) with JSON persistence
Author:
    tunefetch contributors
License:
    PolyForm-Noncommercial-1.0.0 (inherited from musicdl)
Copyright:
    Derivative work of musicdl (https://github.com/CharlesPikachu/musicdl) by Zhenchao Jin.
'''
from __future__ import annotations
import os
import json
import json_repair
from typing import Iterable, Optional, TYPE_CHECKING
if TYPE_CHECKING:
    from .. import SongInfo
from .data import SongInfo
from .misc import IOUtils


'''DownloadCart'''
class DownloadCart():
    '''
    A persistent "shopping cart" holding SongInfo items pending download.
    Items are deduplicated by (source, identifier / song identity) and persisted as JSON
    so the queue survives across sessions.
    '''
    def __init__(self, cart_file: Optional[str] = None, work_dir: str = './'):
        cart_file = cart_file or os.path.join(work_dir, '.cart.json')
        self.cart_file = os.path.abspath(cart_file)
        self.items: list[SongInfo] = []
        self.load()
    '''keyof'''
    @staticmethod
    def keyof(song_info: SongInfo) -> tuple:
        '''dedup key of one cart item'''
        identifier = str(song_info.identifier or '')
        source = str(song_info.source or '')
        if identifier: return (source, identifier)
        return (source, str(song_info.song_name or ''), str(song_info.singers or ''), str(song_info.ext or ''))
    '''add'''
    def add(self, song_infos: Iterable[SongInfo]) -> int:
        '''batch add songs (deduplicated); returns the number of newly added items'''
        added = 0
        existing = {self.keyof(si) for si in self.items}
        for song_info in (song_infos or []):
            if song_info is None: continue
            if isinstance(song_info, dict): song_info = SongInfo.fromdict(song_info)
            for episode in song_info.episodes or []: added += self.add([episode])
            if song_info.episodes: continue
            key = self.keyof(song_info)
            if key in existing: continue
            existing.add(key); self.items.append(song_info); added += 1
        if added: self.save()
        return added
    '''remove'''
    def remove(self, indices: Iterable[int] = None, song_infos: Iterable[SongInfo] = None, clear_all: bool = False) -> int:
        '''batch remove by indices (1-based) or by SongInfo objects; clear_all empties the cart; returns removed count'''
        if clear_all:
            removed, self.items = len(self.items), []
            if removed: self.save()
            return removed
        keys_to_remove = set()
        for idx in (indices or []):
            try: pos = int(idx) - 1
            except (TypeError, ValueError): continue
            if 0 <= pos < len(self.items): keys_to_remove.add(self.keyof(self.items[pos]))
        for song_info in (song_infos or []):
            if song_info is not None: keys_to_remove.add(self.keyof(song_info))
        if not keys_to_remove: return 0
        kept, removed = [], 0
        for song_info in self.items:
            if self.keyof(song_info) in keys_to_remove: removed += 1
            else: kept.append(song_info)
        self.items = kept
        if removed: self.save()
        return removed
    '''clear'''
    def clear(self) -> int:
        '''empty the cart; returns removed count'''
        return self.remove(clear_all=True)
    '''summary'''
    def summary(self) -> list[dict]:
        '''return a list of row dicts for table rendering'''
        return [{'idx': idx, 'song_info': song_info} for idx, song_info in enumerate(self.items, 1)]
    '''save'''
    def save(self) -> str:
        '''persist the cart to the JSON file; returns the cart file path'''
        IOUtils.touchdir(os.path.dirname(self.cart_file))
        with open(self.cart_file, 'w', encoding='utf-8') as fp:
            json.dump([si.todict() for si in self.items], fp, ensure_ascii=False)
        return self.cart_file
    '''load'''
    def load(self) -> list[SongInfo]:
        '''restore the cart from the JSON file; returns loaded items'''
        self.items = []
        if not os.path.isfile(self.cart_file): return self.items
        try:
            with open(self.cart_file, 'r', encoding='utf-8') as fp: raw_items = json_repair.loads(fp.read() or '[]')
        except Exception:
            return self.items
        for raw in (raw_items or []):
            try:
                if isinstance(raw, dict): self.items.append(SongInfo.fromdict(raw))
            except Exception:
                continue
        return self.items
    '''__len__'''
    def __len__(self):
        return len(self.items)
    '''__iter__'''
    def __iter__(self):
        return iter(self.items)
