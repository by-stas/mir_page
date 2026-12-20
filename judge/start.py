"""Runs inside the throwaway container only. Fail closed before reading source."""
import ctypes
import errno
import os
import sys
from pathlib import Path


def check():
    if os.getpid() != 1 or os.getuid() != 65532 or set(os.listdir('/sys/class/net')) - {'lo'}:
        raise RuntimeError('namespace')
    status = dict(line.split(':', 1) for line in Path('/proc/self/status').read_text().splitlines())
    if int(status['CapEff'],16) or int(status['NoNewPrivs']) != 1 or int(status['Seccomp']) != 2:
        raise RuntimeError('privileges')
    if not os.statvfs('/').f_flag & os.ST_RDONLY:
        raise RuntimeError('rootfs')
    cg = Path('/sys/fs/cgroup')
    if int((cg/'memory.max').read_text()) > 536870912 or int((cg/'pids.max').read_text()) > 32:
        raise RuntimeError('cgroups')
    quota, period = (cg/'cpu.max').read_text().split()
    if int(quota) > int(period):
        raise RuntimeError('cpu')
    sc = ctypes.CDLL('libseccomp.so.2')
    sc.seccomp_init.restype = ctypes.c_void_p
    ctx = ctypes.c_void_p(sc.seccomp_init(0x7fff0000))
    if not ctx:
        raise RuntimeError('seccomp')
    for name in ('socket','socketpair','connect','bind','listen','accept','accept4',
                 'sendto','sendmsg','sendmmsg','recvfrom','recvmsg','recvmmsg',
                 'io_uring_setup','io_uring_enter','io_uring_register','unshare',
                 'setns','ptrace','mount','bpf','keyctl','process_vm_writev','process_vm_readv'):
        nr = sc.seccomp_syscall_resolve_name(name.encode())
        if nr < 0 or sc.seccomp_rule_add(ctx, 0x50000 | errno.EPERM, nr, 0) != 0:
            raise RuntimeError('syscall filter')
    if sc.seccomp_load(ctx) != 0:
        raise RuntimeError('filter load')
    sc.seccomp_release(ctx)


try:
    check()
    os.chdir('/work')
    mode = sys.argv[1]
    content = sys.stdin.buffer.read(4 * 1024 * 1024 + 8192)
    if mode == 'build':
        Path('student.cpp').write_bytes(content)
        import subprocess
        build = subprocess.run(['/usr/bin/g++','-std=c++17','-O0','-fmax-errors=3',
                                'student.cpp','-o','solution'], stdout=sys.stderr)
        if build.returncode:
            sys.exit(1)
        if Path('solution').stat().st_size > 4194304:
            sys.exit(2)
        sys.stdout.buffer.write(Path('solution').read_bytes())
        sys.exit(0)
    size = int.from_bytes(content[:4], 'big')
    Path('input').write_bytes(content[4+size:])
    with open('input','rb') as stdin:
        os.dup2(stdin.fileno(), 0)
    if mode == 'cpp':
        Path('solution').write_bytes(content[4:4+size])
        os.chmod('solution', 0o500)
        args = ['/work/solution']
    elif mode == 'code':
        Path('solution.py').write_bytes(content[4:4+size])
        args = ['/usr/bin/python3','-I','-B','-S','solution.py']
    else:
        raise RuntimeError('mode')
    os.execve(args[0], args, {'PATH':'/usr/bin:/bin','HOME':'/work','LANG':'C.UTF-8','TMPDIR':'/work'})
except Exception:
    sys.exit(125)
