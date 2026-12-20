"""Dedicated VM, forced SSH command. All code stays in stdin, never shell arguments."""
import fcntl
import json
import os
from pathlib import Path
import secrets
import selectors
import subprocess
import sys
import tempfile
import time

IMAGE = 'localhost/skillhub-judge:7'
PODMAN = '/usr/bin/podman'


def command(mode, name):
    build = mode == 'build'
    seconds = 12 if build else 3
    return [PODMAN, 'run', '--rm', '--name', name, '--pull=never', '--interactive',
            '--network=none', '--no-hosts', '--ipc=private', '--pid=private',
            '--cgroupns=private', '--read-only', '--read-only-tmpfs=false',
            '--tmpfs=/work:rw,exec,nosuid,nodev,size=64m,mode=1777',
            '--env=TMPDIR=/work', '--cap-drop=ALL', '--security-opt=no-new-privileges',
            '--user=65532:65532', '--log-driver=none', '--cpus=1', '--pids-limit=32',
            '--memory=512m', '--memory-swap=512m', '--ulimit=nofile=64:64',
            '--ulimit=core=0:0', '--ulimit=fsize=16777216:16777216',
            f'--ulimit=cpu={seconds}:{seconds}', f'--timeout={seconds+1}', IMAGE, mode]


def run(mode, payload, deadline):
    name = 'shj-' + secrets.token_hex(12)
    build = mode == 'build'
    end = min(deadline, time.monotonic() + (17 if build else 6))
    data = [bytearray(), bytearray()]
    caps = [4194304 if build else 12288, 8192]
    with tempfile.TemporaryFile() as stdin, selectors.DefaultSelector() as sel:
        stdin.write(payload)
        stdin.seek(0)
        proc = subprocess.Popen(command(mode, name), stdin=stdin, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, start_new_session=True)
        try:
            sel.register(proc.stdout, selectors.EVENT_READ, 0)
            sel.register(proc.stderr, selectors.EVENT_READ, 1)
            while sel.get_map():
                events = sel.select(max(0,end-time.monotonic()))
                if not events or time.monotonic() >= end:
                    return b'', 'Истекло время проверки'
                for key, _ in events:
                    block = os.read(key.fd, 16384)
                    if not block:
                        sel.unregister(key.fileobj)
                        continue
                    if len(data[key.data])+len(block) > caps[key.data]:
                        return b'', 'Превышен лимит вывода'
                    data[key.data].extend(block)
            rc = proc.wait(timeout=max(.1,end-time.monotonic()))
            if rc == 125 or (build and rc in (126,127)):
                raise RuntimeError('sandbox')
            if rc:
                message = 'Ошибка компиляции' if build else 'Ошибка выполнения или превышен лимит ресурсов'
                return b'', (message + ': ' + data[1].decode('utf8','replace'))[:600]
            return bytes(data[0]), ''
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=2)
                subprocess.run([PODMAN,'rm','--force','--time=0',name],
                               stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=5)
            proc.stdout.close()
            proc.stderr.close()


def check(job):
    lang, source, inputs = job['language'], job['source'], job['inputs']
    if lang not in ('cpp','code') or not isinstance(source,str) or not 0<len(source)<=20000:
        raise ValueError('source')
    if not isinstance(inputs,list) or not 1<=len(inputs)<=20 or not all(isinstance(i,str) and len(i)<=2000 for i in inputs):
        raise ValueError('inputs')
    deadline = time.monotonic()+85
    code = source.encode()
    if lang == 'cpp':
        code, error = run('build', code, deadline)
        if error:
            return [dict(output='', error=error, ms=0) for _ in inputs]
    results = []
    for value in inputs:
        start = time.monotonic()
        if start >= deadline:
            raise TimeoutError()
        stdout, error = run(lang, len(code).to_bytes(4,'big')+code+value.encode(), deadline)
        out = stdout.decode('utf8','replace')
        if len(out)>3000:
            error = 'Превышен лимит вывода'
        results.append(dict(output=out[:3000], error=error, ms=int(1000*(time.monotonic()-start))))
    return results


def main():
    if os.getuid()==0 or os.environ.get('SSH_ORIGINAL_COMMAND')!='grade-v1':
        raise PermissionError()
    directory = Path('/run/user')/str(os.getuid())
    os.environ['XDG_RUNTIME_DIR'] = str(directory)
    os.environ['DBUS_SESSION_BUS_ADDRESS'] = 'unix:path='+str(directory/'bus')
    locks = []
    for slot in range(2):
        lock = (directory/f'skillhub-{slot}.lock').open('a')
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            locks.append(lock)
            break
        except BlockingIOError:
            lock.close()
    if not locks:
        raise RuntimeError('busy')
    payload = sys.stdin.buffer.read(400001)
    if len(payload)>400000:
        raise ValueError('size')
    result = check(json.loads(payload))
    print(json.dumps(result,ensure_ascii=True))


if __name__ == '__main__':
    try:
        main()
    except Exception:
        sys.exit(1)
