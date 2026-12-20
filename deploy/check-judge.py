"""End-to-end health check. No external requests from student code."""
from pathlib import Path
import asyncio
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local_fastapi import judge


async def main():
    tasks = [
        ('code', 'print(int(input()) + 1)', ['1','41'], ['2','42']),
        ('cpp', '#include <iostream>\nint main(){int x;std::cin>>x;std::cout<<x+1;}', ['1','41'], ['2','42']),
        ('code', """import os, socket, errno
assert os.getuid() != 0
assert not os.path.exists('/var/lib/brmiroslav')
assert not os.path.exists('/etc/skillhub-judge/client')
assert not os.path.exists('/work/previous')
open('/work/previous','w').close()
try:
    socket.socket()
except OSError as e:
    assert e.errno == errno.EPERM
    print("isolated")
""", ['',''], ['isolated','isolated'])]
    for lang, source, inputs, outputs in tasks:
        tests = [dict(input=i,output=o) for i,o in zip(inputs,outputs)]
        report = await judge.grade('health',lang,source,tests)
        if not all(row['ok'] for row in report):
            raise SystemExit('Проверка не пройдена: '+repr(report))
        print(lang,'OK')


if __name__ == '__main__':
    asyncio.run(main())
