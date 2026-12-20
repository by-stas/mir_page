"""Only transport and comparison live here. Never start a compiler on this host."""
import asyncio
import ipaddress
import json
import os
import time
from collections import deque
from pathlib import Path

from fastapi import HTTPException

LIMIT = 768 * 1024
active = set()
recent = deque()
KEY = Path('/etc/skillhub-judge/client')
HOSTS = Path('/etc/skillhub-judge/known_hosts')


def endpoint():
    try:
        ip = ipaddress.IPv4Address(os.environ.get('SKILLHUB_JUDGE_IP', ''))
        if ip.is_loopback or ip.is_unspecified or ip.is_multicast or ip.is_link_local:
            return None
        if not KEY.is_file() or not HOSTS.is_file():
            return None
        return str(ip)
    except (ValueError, OSError):
        return None


async def remote(address, payload):
    args = ['/usr/bin/ssh', '-F', '/dev/null', '-T', '-i', str(KEY),
            '-o', 'IdentitiesOnly=yes', '-o', 'BatchMode=yes',
            '-o', 'StrictHostKeyChecking=yes', '-o', 'GlobalKnownHostsFile=/dev/null',
            '-o', 'UserKnownHostsFile=' + str(HOSTS), '-o', 'ConnectTimeout=5',
            '-o', 'ForwardAgent=no', '-o', 'ClearAllForwardings=yes',
            '-o', 'PreferredAuthentications=publickey', 'shjudge@' + address, 'grade-v1']
    proc = await asyncio.create_subprocess_exec(*args, stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, limit=LIMIT)
    try:
        proc.stdin.write(payload)
        await proc.stdin.drain()
        proc.stdin.close()
        try:
            await proc.stdout.readexactly(LIMIT + 1)
        except asyncio.IncompleteReadError as reply:
            if await proc.wait() == 0:
                return json.loads(reply.partial)
        raise ValueError('judge transport')
    finally:
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            await proc.wait()


def compare(reply, tests):
    if not isinstance(reply, list) or len(reply) != len(tests):
        raise ValueError('incomplete result')
    protocol = []
    for i, (result, test) in enumerate(zip(reply, tests), 1):
        if not isinstance(result, dict):
            raise ValueError('bad test')
        out, error, ms = (result.get(k) for k in ('output','error','ms'))
        if (not isinstance(out,str) or len(out)>3000 or not isinstance(error,str)
                or len(error)>600 or type(ms) is not int or not 0<=ms<=90000):
            raise ValueError('bad fields')
        expected = test['output']
        protocol.append(dict(index=i, ok=not error and out.rstrip()==expected.rstrip(),
                             output=out, expected=expected, error=error, ms=ms, origin='vm1'))
    return protocol


async def grade(uid, lang, answer, tests):
    address = endpoint()
    if not address:
        raise HTTPException(503, 'Изолированная проверка не настроена. Запуск запрещён.')
    if lang not in ('code','cpp') or not 1 <= len(tests) <= 20 or len(answer)>20000:
        raise HTTPException(400, 'Проверьте код и количество тестов')
    now = time.monotonic()
    while recent and recent[0][0] <= now - 60:
        recent.popleft()
    if uid in active or len(active)>=2 or len(recent)>=30 or sum(u==uid for _,u in recent)>=5:
        raise HTTPException(429, 'Лимит запусков. Повторите через минуту.')
    active.add(uid)
    recent.append((now,uid))
    try:
        payload = json.dumps(dict(language=lang, source=answer, inputs=[t['input'] for t in tests]),
                             ensure_ascii=False).encode()
        reply = await asyncio.wait_for(remote(address, payload), timeout=100)
        return compare(reply, tests)
    except (OSError, ValueError, TypeError, KeyError, RecursionError, asyncio.TimeoutError):
        raise HTTPException(503, 'Изолированная проверка недоступна. Решение не засчитано.') from None
    finally:
        active.discard(uid)
