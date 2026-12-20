"""Run from the installation directory with the service's KLASS_DATA_DIR."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local_fastapi import server
from local_fastapi.recovery import issue

if __name__ == '__main__':
    if not server.DB_PATH.exists():
        raise SystemExit('Проверьте KLASS_DATA_DIR. База не найдена.')
    server.migrate()
    with server.database() as db:
        admins = server.rows(db, "SELECT id, last_name, first_name, middle_name FROM users WHERE role='admin'")
        for user in admins:
            print(*user.values())
        uid = input('Введите ID администратора из списка: ').strip()
        if uid not in {u['id'] for u in admins}:
            raise SystemExit('Такого администратора нет.')
        code = issue(db, uid)
    print('Код на 15 минут:', code)
