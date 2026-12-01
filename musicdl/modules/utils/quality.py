'''
Function:
    Implementation of audio-quality assessment and best-quality picking
Author:
    tunefetch contributors
License:
    PolyForm-Noncommercial-1.0.0 (inherited from musicdl)
Copyright:
    Derivative work of musicdl (https://github.com/CharlesPikachu/musicdl) by Zhenchao Jin.
'''
from __future__ import annotations
import re
from typing import Optional, Tuple, TYPE_CHECKING
if TYPE_CHECKING:
    from .. import SongInfo


'''settings'''
LOSSLESS_EXTENSIONS = {'flac', 'wav', 'alac', 'ape', 'wv', 'tta', 'dsf', 'dff'}
# effective bitrate (kbps) thresholds for level classification
HI_RES_BITRATE = 2000  # ~24bit/96kHz flac or wav territory
LOSSLESS_BITRATE = 800  # CD-stereo flac typically encodes to 700-1000kbps; below this is likely lossy transcoded
HIGH320_BITRATE = 320
STANDARD_BITRATE = 96
# level -> sortable rank (higher is better)
QUALITY_LEVEL_RANKS = {'hi-res': 5, 'lossless': 4, 'claimed-lossless': 3.5, 'high320': 3, 'standard': 2, 'low': 1, 'unknown': 0}
# level -> human friendly label shown in search result tables
QUALITY_LEVEL_LABELS = {'hi-res': 'Hi-Res', 'lossless': 'Lossless', 'claimed-lossless': 'Claim-Lossless', 'high320': '320kbps', 'standard': 'Standard', 'low': 'Low', 'unknown': 'Unknown'}
# --quality filter: keep levels with rank >= threshold
QUALITY_FILTER_RANKS = {'best': -1, 'lossless': QUALITY_LEVEL_RANKS['claimed-lossless'], 'high320': QUALITY_LEVEL_RANKS['high320'], 'standard': -1}
# color mapping for table rendering
QUALITY_LEVEL_COLORS = {'hi-res': 'flac', 'lossless': 'green', 'claimed-lossless': 'yellow', 'high320': 'number', 'standard': None, 'low': None, 'unknown': None}
# score penalty applied when a lossless-ext file turns out to be a disguised lossy one
FAKE_LOSSLESS_SCORE = 45.0
# fallback score for results without measurable size/duration
UNKNOWN_SCORE = 10.0


'''stripprefix'''
def stripprefix(text, prefix: str) -> str:
    '''py3.8-compatible equivalent of str.removeprefix'''
    if text is None: return ''
    text = str(text)
    return text[len(prefix):] if text.startswith(str(prefix)) else text


'''stripsuffix'''
def stripsuffix(text, suffix: str) -> str:
    '''py3.8-compatible equivalent of str.removesuffix'''
    if text is None: return ''
    text = str(text)
    return text[:len(text) - len(suffix)] if str(suffix) and text.endswith(str(suffix)) else text


'''estimatebitratekbps'''
def estimatebitratekbps(file_size_bytes, duration_s) -> Optional[float]:
    '''estimate the effective bitrate (in kbps) from file size and duration; None if not measurable'''
    try:
        file_size_bytes, duration_s = int(file_size_bytes), float(duration_s)
    except (TypeError, ValueError):
        return None
    if file_size_bytes <= 0 or duration_s <= 0: return None
    return file_size_bytes * 8.0 / duration_s / 1000.0


'''assessquality'''
def assessquality(song_info) -> Tuple[str, float, bool]:
    '''
    assess one SongInfo, returns (level, score, is_fake_lossless):
        level in {'hi-res', 'lossless', 'claimed-lossless', 'high320', 'standard', 'low', 'unknown'}
        score is a sortable float, higher means better
        is_fake_lossless marks lossless-ext files whose measured bitrate is far too low
    '''
    ext = stripprefix(str(song_info.ext or '').strip().lower(), '.')
    claimed_lossless = ext in LOSSLESS_EXTENSIONS
    bitrate = estimatebitratekbps(song_info.file_size_bytes, song_info.duration_s)
    is_fake_lossless = False
    if bitrate is None:
        # size/duration unavailable: trust the extension claim only
        if claimed_lossless: level, score = 'claimed-lossless', 70.0
        elif ext: level, score = 'unknown', 30.0
        else: level, score = 'unknown', UNKNOWN_SCORE
        return level, score, is_fake_lossless
    if claimed_lossless and bitrate < HIGH320_BITRATE:
        # claims lossless but bitrate too low for even 320kbps mp3 -> fake lossless
        is_fake_lossless = True
        return 'standard', FAKE_LOSSLESS_SCORE, is_fake_lossless
    if bitrate >= HI_RES_BITRATE: level, score = 'hi-res', 100.0
    elif bitrate >= LOSSLESS_BITRATE: level, score = 'lossless', 90.0
    elif bitrate >= HIGH320_BITRATE: level, score = 'high320', 60.0
    elif bitrate >= STANDARD_BITRATE: level, score = 'standard', 40.0
    else: level, score = 'low', 20.0
    # slight tie-breaker by measured bitrate
    score += min(5.0, bitrate / 1000.0)
    return level, score, is_fake_lossless


'''qualityscore'''
def qualityscore(song_info) -> float:
    '''score one SongInfo by audio quality (fallback to file size when nothing else is known)'''
    _, score, _ = assessquality(song_info)
    if score <= UNKNOWN_SCORE:
        try:
            size_mb = float(song_info.file_size_bytes or 0) / (1024.0 * 1024.0)
            score += min(20.0, size_mb)
        except (TypeError, ValueError):
            pass
    return score


'''normalizeidentity'''
def normalizeidentity(text) -> str:
    '''normalize a song name / singer string for identity grouping'''
    text = str(text or '').strip().lower()
    return re.sub(r'[\s\-_.·(),，。！!？?\[\]【】\'"]+', '', text)


'''songidentity'''
def songidentity(song_info) -> Tuple[str, str]:
    '''return the identity key (normalized song name, normalized singers) of a SongInfo'''
    return normalizeidentity(song_info.song_name), normalizeidentity(song_info.singers)


'''besttrack'''
def besttrack(song_infos: list, policy: str = 'best') -> Optional[object]:
    '''
    pick the best-quality SongInfo among candidates under the given policy:
        best: simply the highest score
        lossless/high320/standard: highest score within the levels allowed by the policy
    '''
    candidates = [si for si in (song_infos or []) if si is not None]
    if not candidates: return None
    min_rank = QUALITY_FILTER_RANKS.get(policy, -1)
    if min_rank >= 0:
        allowed = [si for si in candidates if QUALITY_LEVEL_RANKS.get(assessquality(si)[0], 0) >= min_rank]
        candidates = allowed or candidates
    return max(candidates, key=qualityscore)


'''groupbyidentity'''
def groupbyidentity(song_infos: list) -> dict:
    '''group SongInfo objects by song identity, keeping first-seen order'''
    groups: dict = {}
    for si in (song_infos or []):
        if si is None: continue
        groups.setdefault(songidentity(si), []).append(si)
    return groups


'''pickbesttracks'''
def pickbesttracks(song_infos: list, policy: str = 'best') -> list:
    '''deduplicate by song identity and keep only the best-quality one per identity'''
    best_song_infos: list = []
    for _, candidates in groupbyidentity(song_infos).items():
        picked = besttrack(candidates, policy=policy)
        if picked is not None: best_song_infos.append(picked)
    return best_song_infos


'''filterbyquality'''
def filterbyquality(song_infos: list, policy: str = 'best') -> list:
    '''filter SongInfo list by --quality policy; 'best'/'standard' keeps everything'''
    min_rank = QUALITY_FILTER_RANKS.get(policy, -1)
    if min_rank < 0: return list(song_infos or [])
    return [si for si in (song_infos or []) if si is not None and QUALITY_LEVEL_RANKS.get(assessquality(si)[0], 0) >= min_rank]


'''formatqualitylabel'''
def formatqualitylabel(song_info, with_bitrate: bool = True) -> str:
    '''render a short quality label for the search result table, e.g. "Lossless@985k" / "FAKE!"'''
    level, _, is_fake_lossless = assessquality(song_info)
    label = QUALITY_LEVEL_LABELS.get(level, 'Unknown')
    bitrate = estimatebitratekbps(song_info.file_size_bytes, song_info.duration_s)
    if is_fake_lossless: return 'FAKE!'
    if with_bitrate and bitrate is not None: return f'{label}@{int(bitrate)}k'
    return label
