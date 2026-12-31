'''
Function:
    RFC 6238 TOTP (Authenticator) implementation in pure Python stdlib.
    Works with Google Authenticator / Microsoft Authenticator / 1Password etc.
Author:
    tunefetch contributors (built on CharlesPikachu/musicdl)
License:
    PolyForm-Noncommercial-1.0.0 (inherited from musicdl)
'''
from __future__ import annotations
import hmac
import base64
import struct
import hashlib
import secrets
import time
import urllib.parse
from typing import Optional, Tuple


DEFAULT_STEP = 30
DEFAULT_DIGITS = 6


'''newsecret'''
def new_secret(nbytes: int = 20) -> str:
    '''generate a new base32 secret (160 bits by default, as recommended by RFC 4226)'''
    return base64.b32encode(secrets.token_bytes(nbytes)).decode('ascii').rstrip('=')


'''decodesecret'''
def _decodesecret(secret: str) -> bytes:
    secret = ''.join(ch for ch in str(secret or '') if ch != ' ').upper()
    padding = '=' * ((8 - len(secret) % 8) % 8)
    return base64.b32decode(secret + padding, casefold=True)


'''hotp'''
def hotp(secret: str, counter: int, digits: int = DEFAULT_DIGITS, digest: str = 'sha1') -> str:
    '''RFC 4226 HOTP'''
    key = _decodesecret(secret)
    msg = struct.pack('>Q', counter)
    mac = hmac.new(key, msg, getattr(hashlib, digest)).digest()
    offset = mac[-1] & 0x0F
    code = (struct.unpack('>I', mac[offset:offset + 4])[0] & 0x7FFFFFFF) % (10 ** digits)
    return str(code).zfill(digits)


'''totpat'''
def totp_at(secret: str, timestamp: Optional[float] = None, step: int = DEFAULT_STEP, digits: int = DEFAULT_DIGITS) -> str:
    '''the TOTP code valid at the given unix timestamp (None means now)'''
    if timestamp is None: timestamp = time.time()
    return hotp(secret, int(timestamp // step), digits=digits)


'''verify'''
def verify(secret: str, code: str, window: int = 1, step: int = DEFAULT_STEP, digits: int = DEFAULT_DIGITS,
           at: Optional[float] = None, exclude_timestep: Optional[int] = None) -> Tuple[bool, int]:
    '''
    verify a code with +/- `window` timesteps of clock-drift tolerance.
    returns (ok, timestep); timestep is the matched counter, -1 on failure.
    `exclude_timestep` rejects that timestep and every earlier one (replay protection).
    '''
    code = str(code or '').strip().replace(' ', '')
    if (not code.isdigit()) or (len(code) != digits): return False, -1
    if at is None: at = time.time()
    center = int(at // step)
    for timestep in range(center - window, center + window + 1):
        if (exclude_timestep is not None) and (timestep <= exclude_timestep): continue
        if hmac.compare_digest(hotp(secret, timestep, digits=digits), code): return True, timestep
    return False, -1


'''otpauthuri'''
def otpauth_uri(secret: str, account: str, issuer: str, digits: int = DEFAULT_DIGITS, step: int = DEFAULT_STEP) -> str:
    '''otpauth:// URI understood by every authenticator app'''
    label = urllib.parse.quote('%s:%s' % (issuer, account))
    params = urllib.parse.urlencode({'secret': secret, 'issuer': issuer, 'algorithm': 'SHA1', 'digits': str(digits), 'period': str(step)})
    return 'otpauth://totp/%s?%s' % (label, params)
