"""Single-use codes. Only the server operator may issue a code for an admin."""
import hashlib
import secrets
from datetime import datetime, timezone, timedelta
from fastapi.responses import JSONResponse


def expiry():
    return (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat(timespec='milliseconds').replace('+00:00', 'Z')


def digest(code):
    return hashlib.sha256(code.encode()).hexdigest()


def issue(db, uid):
    code = secrets.token_hex(16)
    db.execute('INSERT OR REPLACE INTO recovery_codes VALUES (?,?,?)', (uid, digest(code), expiry()))
    return '-'.join(code[i:i+8] for i in range(0, 32, 8))


def handle(s, db, request, data):
    action = data['action']
    bad = s.bad
    db.execute('BEGIN IMMEDIATE')
    if action in ('recoveryStudents', 'issueCode'):
        admin = s.require_user(db, request)
        if admin['role'] != 'admin':
            bad('Только для администратора', 403)
        if action == 'recoveryStudents':
            return {'students': s.rows(db, """SELECT id,last_name,first_name,middle_name,created_at
                FROM users WHERE role='student' ORDER BY last_name,first_name""")}
        bucket = 'issue:' + admin['id']
    else:
        bucket = 'reset:' + (request.client.host if request.client else 'local')
    db.execute('DELETE FROM recovery_limits WHERE expires_at<=?', (s.now(),))
    db.execute('DELETE FROM recovery_codes WHERE expires_at<=?', (s.now(),))
    db.execute("""INSERT INTO recovery_limits VALUES (?,1,?)
        ON CONFLICT(bucket) DO UPDATE SET attempts=attempts+1""", (bucket, expiry()))
    if s.row(db, 'SELECT attempts FROM recovery_limits WHERE bucket=?', bucket)['attempts'] > 10:
        bad('Слишком много попыток. Повторите через 15 минут', 429)

    def reject(message):
        db.commit()
        bad(message)

    password = data.get('password')
    if not isinstance(password, str) or not 12 <= len(password) <= 128:
        bad('Пароль должен содержать от 12 до 128 символов')
    if action == 'issueCode':
        stored = s.row(db, 'SELECT password_hash FROM users WHERE id=?', admin['id'])
        if not s.password_ok(password, stored['password_hash']):
            reject('Проверьте пароль администратора')
        target = s.row(db, "SELECT id FROM users WHERE id=? AND role='student'", s.text(data.get('userId')))
        if not target:
            bad('Ученик не найден')
        result = {'code': issue(db, target['id'])}
    else:
        code = s.text(data.get('code'), 100).replace('-', '').lower()
        user = s.row(db, """SELECT u.* FROM users u JOIN recovery_codes c ON c.user_id=u.id
            WHERE c.digest=? AND c.expires_at>?""", digest(code), s.now())
        if not user:
            reject('Код неверен, уже использован или просрочен')
        uid = user['id']
        db.execute('UPDATE users SET password_hash=? WHERE id=?', (s.password_hash(password), uid))
        db.execute('DELETE FROM recovery_codes WHERE user_id=?', (uid,))
        db.execute('DELETE FROM sessions WHERE user_id=?', (uid,))
        db.execute('DELETE FROM login_attempts WHERE name_key=?',
                   (s.key(user['last_name'], user['first_name'], user['middle_name']),))
        result = {'ok': True}
    db.execute('DELETE FROM recovery_limits WHERE bucket=?', (bucket,))
    return JSONResponse(result, headers={'Cache-Control': 'no-store'})
