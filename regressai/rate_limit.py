"""Atomic AI admission control; Redis on Vercel, memory only for local preview."""
import hashlib
import ipaddress
import os
import threading
import time
from collections import defaultdict
from datetime import datetime, timezone

import certifi
import httpx
from fastapi import HTTPException

# One transaction checks both daily budgets and an IP cooldown before reserving.
# All keys expire automatically. Rejected requests do not consume the daily budget.
LUA = """
local ip = tonumber(redis.call('GET', KEYS[1]) or '0')
local total = tonumber(redis.call('GET', KEYS[2]) or '0')
if ip >= tonumber(ARGV[1]) then return 1 end
if total >= tonumber(ARGV[2]) then return 2 end
if redis.call('EXISTS', KEYS[3]) == 1 then return 3 end
redis.call('INCR', KEYS[1]); redis.call('EXPIRE', KEYS[1], ARGV[3])
redis.call('INCR', KEYS[2]); redis.call('EXPIRE', KEYS[2], ARGV[3])
redis.call('SET', KEYS[3], '1', 'EX', ARGV[4])
return 0
"""
_lock = threading.Lock()
_local_day = None
_local_counts = defaultdict(int)
_local_cooldowns = {}


def redis_config():
    url = os.getenv('UPSTASH_REDIS_REST_URL') or os.getenv('KV_REST_API_URL')
    token = os.getenv('UPSTASH_REDIS_REST_TOKEN') or os.getenv('KV_REST_API_TOKEN')
    if url and token and url.startswith('https://'):
        return url.rstrip('/'), token
    return None


def hosted():
    return os.getenv('VERCEL') == '1' or bool(os.getenv('VERCEL_ENV'))


def ready():
    return bool(redis_config()) or not hosted()


def limits():
    return (max(1, int(os.getenv('REGRESSAI_IP_DAILY_LIMIT', '4'))),
            max(1, int(os.getenv('REGRESSAI_GLOBAL_DAILY_LIMIT', '10'))),
            max(1, int(os.getenv('REGRESSAI_IP_COOLDOWN_SECONDS', '240'))))


def client_key(request):
    # Vercel overwrites this header at its edge. Outside Vercel use the direct peer.
    raw = request.headers.get('x-vercel-forwarded-for') if hosted() else (request.client.host if request.client else None)
    try:
        address = ipaddress.ip_address(raw or '')
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
            address = address.ipv4_mapped
        # Group IPv6 addresses by /64 to discourage trivial address rotation.
        identity = str(ipaddress.ip_network(f'{address}/64', strict=False)) if address.version == 6 else str(address)
    except ValueError:
        if hosted():
            raise HTTPException(503, 'Client network could not be verified. AI unavailable.')
        identity = 'local-preview'
    return hashlib.sha256(identity.encode()).hexdigest()


def reserve(request):
    global _local_day
    key = client_key(request)
    try:
        ip_limit, total_limit, cooldown = limits()
        now = datetime.now(timezone.utc)
        day = now.date().isoformat()
        ttl = 86400 - (now.hour * 3600 + now.minute * 60 + now.second) + 60
        cfg = redis_config()
        if cfg:
            url, token = cfg
            prefix = 'regressai:ai:v1:'
            keys = [prefix + day + ':ip:' + key, prefix + day + ':total', prefix + 'cooldown:' + key]
            # Credentials are never sent to the model worker or browser.
            with httpx.Client(timeout=5, verify=certifi.where(), follow_redirects=False) as client:
                resp = client.post(url, headers={'Authorization': 'Bearer ' + token}, json=['EVAL', LUA, 3, *keys, ip_limit, total_limit, ttl, cooldown])
                resp.raise_for_status()
                result = resp.json()['result']
            if type(result) is not int or result not in (0,1,2,3):
                raise ValueError('Invalid rate limit response')
        elif hosted():
            raise ValueError('No distributed limiter configured')
        else:
            with _lock:
                if _local_day != day:
                    _local_day = day
                    _local_counts.clear()
                t = time.monotonic()
                for k, expiry in list(_local_cooldowns.items()):
                    if expiry <= t: del _local_cooldowns[k]
                if _local_counts[key] >= ip_limit: result = 1
                elif _local_counts['total'] >= total_limit: result = 2
                elif key in _local_cooldowns: result = 3
                else:
                    _local_counts[key] += 1
                    _local_counts['total'] += 1
                    _local_cooldowns[key] = t + cooldown
                    result = 0
    except (ValueError, KeyError, TypeError, httpx.HTTPError):
        raise HTTPException(503, 'AI quota protection is unavailable. Try Deterministic QA.') from None
    if result in (1, 2):
        msg = 'Daily AI limit for your network reached.' if result == 1 else 'Daily public AI budget reached.'
        raise HTTPException(429, msg + ' Try again after midnight UTC or use Deterministic QA.', headers={'Retry-After': str(max(1, ttl-60))})
    if result == 3:
        raise HTTPException(429, 'Please wait between AI investigations or use Deterministic QA.', headers={'Retry-After': str(cooldown)})
