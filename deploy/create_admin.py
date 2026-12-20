"""Run locally on the server before exposing a fresh installation."""
import getpass
import sys
from pathlib import Path
from uuid import uuid4
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from local_fastapi import server as s
s.migrate()
with s.database() as db:
    if s.row(db,"SELECT 1 FROM users WHERE role='admin'"):
        raise SystemExit('Администратор уже существует. Его учётная запись сохранена.')
    last=s.name(input('Фамилия: ')); first=s.name(input('Имя: ')); middle=s.name(input('Отчество: '))
    if not all((last,first,middle)) or max(map(len,(last,first,middle)))>80: raise SystemExit('Проверьте ФИО.')
    password=getpass.getpass('Пароль (12–128 символов): ')
    if not 12<=len(password)<=128 or password!=getpass.getpass('Повторите пароль: '): raise SystemExit('Пароли не совпадают или неверная длина.')
    db.execute('INSERT INTO users (id,first_name,middle_name,last_name,password_hash,role,created_at) VALUES (?,?,?,?,?,?,?)',
        (str(uuid4()),first,middle,last,s.password_hash(password),'admin',s.now()))
print('Администратор создан. Пароль хранится только в виде PBKDF2-хеша.')
