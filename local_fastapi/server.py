"""Standalone local backend for the Klass UI. Run: python -m local_fastapi.server"""
from __future__ import annotations

import hashlib
from local_fastapi import judge
import hmac
import json
import os
import secrets
import sqlite3
from contextlib import asynccontextmanager, contextmanager, closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get('KLASS_DATA_DIR', ROOT / 'local_fastapi' / 'data')).resolve()
DB_PATH = DATA / 'klass.sqlite3'
FILES = DATA / 'files'
WEB = ROOT / 'local_web' / 'dist'
COOKIE = 'klass_session'

@asynccontextmanager
async def lifespan(_app):
    migrate()
    FILES.mkdir(parents=True, exist_ok=True)
    yield


app = FastAPI(title='BrMiroslav', lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
if os.getenv('KLASS_DOMAIN'):
    from starlette.middleware.trustedhost import TrustedHostMiddleware
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[os.environ['KLASS_DOMAIN'], '127.0.0.1'],
                       www_redirect=False)


@app.get('/healthz')
def health():
    with database() as db:
        db.execute('SELECT grade_mode FROM lessons LIMIT 1')
    return {'ok': True}



def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')


def notify(db, user_id, title, body, href):
    db.execute('INSERT INTO notifications VALUES (?,?,?,?,?,?,NULL)',
        (str(uuid4()), user_id, title[:180], body[:300], href, now()))


@contextmanager
def database():
    DATA.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_PATH, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def row(db, sql, *args):
    result = db.execute(sql, args).fetchone()
    return dict(result) if result else None


def rows(db, sql, *args):
    return [dict(r) for r in db.execute(sql, args).fetchall()]


def migrate():
    # Snapshot an existing installation before the first BrMiroslav schema change.
    if DB_PATH.exists():
        with closing(sqlite3.connect(DB_PATH)) as source:
            applied = source.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='local_migrations'").fetchone()
            pending = not applied or any(not source.execute('SELECT 1 FROM local_migrations WHERE name=?', (f.name,)).fetchone() for f in (ROOT / 'drizzle').glob('*.sql'))
            if pending:
                backup_dir = DATA / 'backups'
                backup_dir.mkdir(parents=True, exist_ok=True)
                backup = backup_dir / ('klass-before-update-' + datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f') + '.sqlite3')
                with closing(sqlite3.connect(backup)) as target:
                    source.backup(target)
    with database() as db:
        db.execute('CREATE TABLE IF NOT EXISTS local_migrations (name TEXT PRIMARY KEY)')
        for file in sorted((ROOT / 'drizzle').glob('*.sql')):
            if row(db, 'SELECT name FROM local_migrations WHERE name=?', file.name):
                continue
            for statement in file.read_text('utf-8').split('--> statement-breakpoint'):
                if statement.strip():
                    db.execute(statement)
            db.execute('INSERT INTO local_migrations VALUES (?)', (file.name,))


def bad(message, code=400):
    raise HTTPException(code, message)


@app.exception_handler(HTTPException)
async def errors(_request, exc):
    return JSONResponse({'error': exc.detail}, status_code=exc.status_code)


def origin(request: Request):
    value = request.headers.get('origin')
    if value and value != str(request.base_url).rstrip('/'):
        bad('Недопустимый источник запроса', 403)


def name(value):
    return ' '.join(value.strip().split()) if isinstance(value, str) else ''


def key(last, first, middle):
    return '|'.join(name(x).casefold() for x in (last, first, middle))


def password_hash(password):
    salt = os.urandom(16)
    value = hashlib.pbkdf2_hmac('sha256', password.encode(), salt, 210000)
    return f'pbkdf2-sha256:210000:{salt.hex()}:{value.hex()}'


def password_ok(password, stored):
    try:
        algo, rounds, salt, digest = stored.split(':')
        return algo == 'pbkdf2-sha256' and rounds == '210000' and hmac.compare_digest(
            hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), 210000), bytes.fromhex(digest))
    except (ValueError, AttributeError):
        return False


def session_user(db, request):
    token = request.cookies.get(COOKIE, '')
    if len(token) != 64:
        return None
    return row(db, '''SELECT u.id,u.first_name,u.middle_name,u.last_name,u.role,u.created_at
        FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires_at>?''',
        hashlib.sha256(token.encode()).hexdigest(), now())


def require_user(db, request):
    user = session_user(db, request)
    if not user:
        bad('Войдите в систему', 401)
    return user


def session(db, response, user_id):
    token = secrets.token_hex(32)
    db.execute('INSERT INTO sessions (token_hash,user_id,expires_at) VALUES (?,?,?)',
        (hashlib.sha256(token.encode()).hexdigest(), user_id,
         (datetime.now(timezone.utc) + timedelta(days=30)).isoformat().replace('+00:00', 'Z')))
    response.set_cookie(COOKIE, token, max_age=30 * 86400, httponly=True, samesite='lax', secure=os.environ.get('KLASS_SECURE_COOKIE', '0') == '1')


def text(value, maximum=5000):
    return value.strip()[:maximum] if isinstance(value, str) else ''


def timestamp(value, label='дата'):
    try:
        dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if dt.tzinfo is None: dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')
    except (ValueError, TypeError, AttributeError):
        bad('Некорректная ' + label)


def integer(value, low, high):
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return low


@app.get('/api/account/me')
def me(request: Request):
    with database() as db:
        return {'user': session_user(db, request)}


@app.post('/api/account')
async def account(request: Request):
    origin(request)
    data = await request.json()
    action = data.get('action')
    with database() as db:
        if action in ('recoveryStudents', 'issueCode', 'resetPassword'):
            import sys
            from local_fastapi.recovery import handle
            return handle(sys.modules[__name__], db, request, data)
        if action == 'logout':
            token = request.cookies.get(COOKIE, '')
            db.execute('DELETE FROM sessions WHERE token_hash=?', (hashlib.sha256(token.encode()).hexdigest(),))
            result = JSONResponse({'ok': True})
            result.delete_cookie(COOKIE)
            return result
        first, middle, last = (name(data.get(field)) for field in ('firstName', 'middleName', 'lastName'))
        password = data.get('password')
        if not all((first, middle, last)) or max(map(len, (first, middle, last))) > 80:
            bad('Укажите фамилию, имя и отчество (до 80 символов каждое)')
        if not isinstance(password, str) or not 12 <= len(password) <= 128:
            bad('Пароль должен содержать от 12 до 128 символов')
        if action == 'register':
            if os.environ.get('KLASS_REQUIRE_ADMIN_BOOTSTRAP') == '1' and not row(db,"SELECT 1 FROM users WHERE role='admin'"):
                bad('Администратор ещё не создал платформу',503)
            if session_user(db, request):
                bad('Вы уже вошли в систему')
            uid = str(uuid4())
            db.execute('''INSERT INTO users (id,first_name,middle_name,last_name,password_hash,role,created_at)
                VALUES (?,?,?,?,?,CASE WHEN EXISTS(SELECT 1 FROM users) THEN 'student' ELSE 'admin' END,?)''',
                (uid, first, middle, last, password_hash(password), now()))
        elif action == 'login':
            k = key(last, first, middle)
            attempt = row(db, 'SELECT * FROM login_attempts WHERE name_key=?', k)
            if attempt and attempt['blocked_until'] and attempt['blocked_until'] > now():
                bad('Слишком много попыток. Повторите через 15 минут', 429)
            users = rows(db, 'SELECT * FROM users WHERE password_hash IS NOT NULL')
            matches = [u for u in users if key(u['last_name'], u['first_name'], u['middle_name']) == k and password_ok(password, u['password_hash'])]
            if len(matches) != 1:
                fresh = not attempt or datetime.now(timezone.utc) - datetime.fromisoformat(attempt['updated_at'].replace('Z', '+00:00')) > timedelta(minutes=15)
                n = 1 if fresh else attempt['attempts'] + 1
                blocked = (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat().replace('+00:00', 'Z') if n >= 5 else None
                db.execute('''INSERT INTO login_attempts VALUES (?,?,?,?) ON CONFLICT(name_key)
                    DO UPDATE SET attempts=excluded.attempts,blocked_until=excluded.blocked_until,updated_at=excluded.updated_at''', (k, n, blocked, now()))
                db.commit()
                bad('Неверное ФИО или пароль', 401)
            db.execute('DELETE FROM login_attempts WHERE name_key=?', (k,))
            uid = matches[0]['id']
        else:
            bad('Неизвестное действие')
        response = JSONResponse({'ok': True})
        session(db, response, uid)
        return response


def lesson_access(db, lesson_id, user):
    lesson = row(db, 'SELECT * FROM lessons WHERE id=?', lesson_id)
    if not lesson:
        return None
    if user['role'] == 'admin':
        return lesson
    return row(db, '''SELECT l.* FROM lessons l JOIN effective_enrollments e ON e.lesson_id=l.id
        WHERE l.id=? AND e.user_id=?''', lesson_id, user['id'])


def step_access(db, step_id, user):
    step = row(db, '''SELECT s.*,b.lesson_id,b.is_open,b.opens_at,b.closes_at,b.accept_partial
        FROM steps s JOIN blocks b ON b.id=s.block_id WHERE s.id=?''', step_id)
    if not step or not lesson_access(db, step['lesson_id'], user):
        return None
    if user['role'] != 'admin' and (not step['is_open'] or step['opens_at'] and step['opens_at'] > now()):
        return None
    return step


SCHOOL_MARKS = ('5+', '5', '5-', '4+', '4', '4-', '3+', '3', '3-', '2+', '2', '2-')


def journal_settings(db, lesson_id, data):
    if 'attendanceEnabled' in data:
        enabled = data['attendanceEnabled']
        if type(enabled) is not bool:
            bad('Проверьте настройки посещаемости')
        db.execute('UPDATE lessons SET attendance_enabled=? WHERE id=?', (enabled, lesson_id))
    if 'gradeMode' in data or 'percentGrade' in data:
        mode = data.get('gradeMode', 'percent' if data.get('percentGrade') else 'points')
        if mode not in ('points', 'percent', 'school', 'none'):
            bad('Неизвестная шкала оценок')
        db.execute('UPDATE lessons SET grade_mode=?,percent_grade=? WHERE id=?',
                   (mode, mode == 'percent', lesson_id))


def journal_grade(db, lesson, uid):
    mode = lesson['grade_mode']
    if mode == 'none':
        return None, ''
    table = 'school_grades' if mode == 'school' else 'grades'
    mark = row(db, f'SELECT value,comment FROM {table} WHERE lesson_id=? AND user_id=?', lesson['id'], uid)
    value = mark['value'] if mark else None
    return computed_grade(db, lesson, uid, value), mark['comment'] if mark else ''


def computed_grade(db, lesson, user_id, recorded):
    if not lesson['percent_grade']:
        return recorded
    total = row(db, '''SELECT COUNT(*) AS n FROM steps s JOIN blocks b ON b.id=s.block_id
        WHERE b.lesson_id=? AND s.type IN ('manual','quiz','code','cpp')''', lesson['id'])['n']
    if not total:
        return None
    accepted = rows(db, '''SELECT s.step_id,s.penalty,s.protocol,t.type,b.accept_partial FROM submissions s
        JOIN steps t ON t.id=s.step_id JOIN blocks b ON b.id=t.block_id
        WHERE b.lesson_id=? AND s.user_id=? AND s.status='accepted' ''', lesson['id'], user_id)
    best = {}
    for s in accepted:
        weight = 1
        if s['accept_partial'] and s['type'] in ('code', 'cpp'):
            try:
                cases = json.loads(s['protocol'])
                if cases:
                    weight = sum(c['ok'] is True for c in cases) / len(cases)
            except (ValueError, TypeError, KeyError):
                pass
        best[s['step_id']] = max(best.get(s['step_id'], 0), max(0, weight * 100 - s['penalty']))
    return round(sum(best.values()) / total)


@app.get('/api/state')
def state(request: Request, lesson: str | None = None, course: str | None = None):
    with database() as db:
        user = require_user(db, request)
        admin = user['role'] == 'admin'
        if course:
            current = row(db, 'SELECT * FROM courses WHERE id=?', course)
            if not current:
                bad('Курс не найден', 404)
            lessons = rows(db, 'SELECT * FROM lessons WHERE course_id=? ORDER BY starts_at', course) if admin else rows(db,
                'SELECT l.* FROM lessons l JOIN effective_enrollments e ON e.lesson_id=l.id WHERE l.course_id=? AND e.user_id=? ORDER BY l.starts_at', course, user['id'])
            if not admin and not lessons and not row(db, 'SELECT 1 FROM course_members WHERE course_id=? AND user_id=?', course, user['id']):
                bad('Курс недоступен', 403)
            students = rows(db, '''SELECT DISTINCT u.id,u.first_name,u.middle_name,u.last_name FROM users u
                WHERE u.id IN (SELECT user_id FROM course_members WHERE course_id=? UNION SELECT e.user_id FROM effective_enrollments e JOIN lessons l ON l.id=e.lesson_id WHERE l.course_id=?)
                ORDER BY u.last_name,u.first_name''', course, course) if admin else [user]
            journal = []
            for student in students:
                marks = []
                for item in lessons:
                    enrolled = row(db, 'SELECT 1 FROM effective_enrollments WHERE lesson_id=? AND user_id=?', item['id'], student['id'])
                    if not enrolled:
                        marks.append({'lessonId': item['id'], 'grade': None, 'attendance': None, 'enrolled': False})
                        continue
                    grade, comment = journal_grade(db, item, student['id'])
                    attendance = row(db, 'SELECT status,arrived_at FROM attendance WHERE lesson_id=? AND user_id=?',
                                     item['id'], student['id']) if item['attendance_enabled'] else None
                    marks.append({'lessonId': item['id'], 'grade': grade, 'gradeMode': item['grade_mode'],
                        'comment': comment, 'attendanceEnabled': bool(item['attendance_enabled']),
                        'attendance': attendance['status'] if attendance else None,
                        'arrivedAt': attendance['arrived_at'] if attendance else None, 'enrolled': True})
                values = [m['grade'] for m in marks if isinstance(m['grade'], (int,float))]
                school = [int(m['grade'][0]) for m in marks if isinstance(m['grade'], str)]
                journal.append({**student, 'marks': marks,
                    'schoolAverage': round(sum(school)/len(school), 1) if school else None,
                    'average': round(sum(values) / len(values), 1) if values else None})
            available = rows(db, 'SELECT id,title,starts_at,course_id FROM lessons WHERE course_id IS NULL OR course_id=? ORDER BY starts_at', course) if admin else []
            return {'user': user, 'course': current, 'lessons': lessons, 'journal': journal, 'availableLessons': available, 'finalGrades': [{**student, **(row(db,'SELECT value,comment,updated_at FROM course_grades WHERE course_id=? AND user_id=?',course,student['id']) or {'value':None,'comment':'','updated_at':None})} for student in students]}
        if not lesson:
            lessons = rows(db, 'SELECT * FROM lessons ORDER BY starts_at') if admin else rows(db,
                'SELECT l.* FROM lessons l JOIN effective_enrollments e ON e.lesson_id=l.id WHERE e.user_id=? ORDER BY l.starts_at', user['id'])
            students = rows(db, "SELECT id,first_name,middle_name,last_name FROM users WHERE role='student' ORDER BY last_name,first_name") if admin else []
            courses = rows(db, """SELECT c.*,COUNT(l.id) AS lesson_count FROM courses c LEFT JOIN lessons l ON l.course_id=c.id
                WHERE ? OR c.id IN (SELECT course_id FROM course_members WHERE user_id=? UNION SELECT l.course_id FROM lessons l JOIN enrollments e ON e.lesson_id=l.id WHERE e.user_id=?)
                GROUP BY c.id ORDER BY c.created_at DESC""", admin, user['id'], user['id'])
            return {'user': user, 'lessons': lessons, 'students': students, 'courses': courses}
        current = lesson_access(db, lesson, user)
        if not current:
            bad('Занятие не найдено', 404)
        members = rows(db, '''SELECT u.id,u.first_name,u.middle_name,u.last_name FROM users u JOIN effective_enrollments e ON e.user_id=u.id
            WHERE e.lesson_id=? ORDER BY u.last_name,u.first_name''', lesson) if admin else [user]
        blocks = rows(db, 'SELECT * FROM blocks WHERE lesson_id=? ORDER BY position', lesson) if admin else rows(db,
            'SELECT * FROM blocks WHERE lesson_id=? AND is_open=1 AND (opens_at IS NULL OR opens_at<=?) ORDER BY position', lesson, now())
        steps = rows(db, f"SELECT * FROM steps WHERE block_id IN ({','.join('?' for _ in blocks)}) ORDER BY position", *(b['id'] for b in blocks)) if blocks else []
        journal = []
        if current['attendance_enabled'] or current['grade_mode'] != 'none':
            attendance = {a['user_id']: a for a in rows(db,
                'SELECT * FROM attendance WHERE lesson_id=? AND (? OR user_id=?)',
                lesson, admin, user['id'])} if current['attendance_enabled'] else {}
            for person in members:
                uid = person['id']
                mark, comment = journal_grade(db, current, uid)
                visit = attendance.get(uid, {})
                journal.append({**person, 'value': mark, 'comment': comment,
                                'status': visit.get('status'), 'arrived_at': visit.get('arrived_at')})
        submissions = rows(db, '''SELECT s.*,u.first_name,u.middle_name,u.last_name FROM submissions s JOIN steps t ON t.id=s.step_id
            JOIN blocks b ON b.id=t.block_id JOIN users u ON u.id=s.user_id WHERE b.lesson_id=? ORDER BY s.created_at DESC''', lesson) if admin else rows(db,
            '''SELECT s.* FROM submissions s JOIN steps t ON t.id=s.step_id JOIN blocks b ON b.id=t.block_id
            WHERE b.lesson_id=? AND s.user_id=? ORDER BY s.created_at DESC''', lesson, user['id'])
        if not admin:
            steps = [{**s, 'answer': None, 'tests': s['tests'] if s['type'] in ('code', 'cpp') else None} for s in steps]
        return {'judgeConfigured': bool(judge.endpoint()), 'user': user, 'lesson': current, 'members': members, 'blocks': blocks, 'steps': steps, 'journal': journal, 'submissions': submissions}


@app.post('/api/state')
async def change(request: Request):
    origin(request)
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 1048576:
            bad('Слишком большой запрос', 413)
        raw.extend(chunk)
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        bad('Некорректный запрос')
    if not isinstance(data, dict):
        bad('Некорректный запрос')
    action = data.get('action')
    with database() as db:
        user = require_user(db, request)
        admin = user['role'] == 'admin'
        if action == 'createCourse':
            if not admin: bad('Недостаточно прав', 403)
            title = text(data.get('title'), 180)
            if not title: bad('Укажите название курса')
            uid = str(uuid4())
            db.execute('INSERT INTO courses (id,title,description,created_at) VALUES (?,?,?,?)', (uid, title, text(data.get('description'), 2000), now()))
            return {'ok': True, 'id': uid}
        if action == 'updateCourse':
            if not admin: bad('Нет доступа',403)
            cid=data.get('courseId')
            if not row(db,'SELECT 1 FROM courses WHERE id=?',cid): bad('Курс не найден',404)
            title=text(data.get('title'),180)
            if not title: bad('Укажите название курса')
            db.execute('UPDATE courses SET title=?,description=? WHERE id=?',(title,text(data.get('description'),2000),cid))
            return {'ok':True}
        if action == 'finalGrade':
            if not admin: bad('Нет доступа',403)
            cid, uid = data.get('courseId'), data.get('userId')
            if not row(db,'''SELECT 1 FROM course_members WHERE course_id=? AND user_id=? UNION SELECT 1 FROM effective_enrollments e JOIN lessons l ON l.id=e.lesson_id WHERE l.course_id=? AND e.user_id=?''',cid,uid,cid,uid): bad('Ученик не записан на курс')
            value=data.get('value')
            if value is not None and (isinstance(value,bool) or not isinstance(value,int) or not 0<=value<=100): bad('Оценка от 0 до 100')
            db.execute('''INSERT INTO course_grades VALUES (?,?,?,?,?,?) ON CONFLICT(course_id,user_id) DO UPDATE SET value=excluded.value,comment=excluded.comment,updated_at=excluded.updated_at,updated_by=excluded.updated_by''', (cid,uid,value,text(data.get('comment'),1000),now(),user['id']))
            notify(db,uid,'Итоговая оценка обновлена',row(db,'SELECT title FROM courses WHERE id=?',cid)['title'],'/course/'+cid+'#final-grades')
            return {'ok':True}
        if action == 'setCourseLessons':
            if not admin: bad('Недостаточно прав', 403)
            cid = data.get('courseId')
            if not row(db, 'SELECT id FROM courses WHERE id=?', cid): bad('Курс не найден', 404)
            ids = list(dict.fromkeys((data.get('lessonIds') or [])[:500]))
            for uid in ids:
                item = row(db, 'SELECT course_id FROM lessons WHERE id=?', uid)
                if not item or item['course_id'] and item['course_id'] != cid: bad('Занятие уже находится в другом курсе')
            added = [lid for lid in ids if row(db, 'SELECT course_id FROM lessons WHERE id=?', lid)['course_id'] != cid]
            for lid in added:
                item = row(db, 'SELECT title FROM lessons WHERE id=?', lid)
                for member in rows(db, 'SELECT user_id FROM course_members WHERE course_id=?', cid):
                    if member['user_id'] != user['id']:
                        notify(db, member['user_id'], 'Новое занятие', item['title'], '/lesson/' + lid)
            db.execute('UPDATE lessons SET course_id=NULL WHERE course_id=?', (cid,))
            db.executemany('UPDATE lessons SET course_id=? WHERE id=?', [(cid, uid) for uid in ids])
            return {'ok': True}
        if action == 'createLesson':
            if not admin: bad('Недостаточно прав', 403)
            title, starts, location = (text(data.get(k), n) for k, n in (('title',180),('startsAt',40),('location',180)))
            starts = timestamp(starts, 'дата занятия')
            if not title or not location: bad('Заполните название и место')
            cid = data.get('courseId') or None
            if cid and not row(db, 'SELECT id FROM courses WHERE id=?', cid): bad('Курс не найден')
            uid = str(uuid4())
            db.execute('''INSERT INTO lessons (id,title,starts_at,duration,location,type,has_test,percent_grade,outside_penalty,attempt_penalty,course_id)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)''', (uid,title,starts,integer(data.get('duration'),15,480),location,
                    'olympiad' if data.get('type')=='olympiad' else 'regular',int(bool(data.get('hasTest'))),0,0,0,cid))
            journal_settings(db, uid, data)
            for student_id in (data.get('students') or [])[:500]:
                if row(db, "SELECT id FROM users WHERE id=? AND role='student'", student_id):
                    db.execute('INSERT OR IGNORE INTO enrollments (lesson_id,user_id) VALUES (?,?)', (uid,student_id))
            for member in rows(db, 'SELECT user_id FROM effective_enrollments WHERE lesson_id=?', uid):
                if member['user_id'] != user['id']:
                    notify(db, member['user_id'], 'Новое занятие', title, '/lesson/' + uid)
            return {'ok': True, 'id': uid}
        if action in ('updateLesson','attendance','grade','addBlock'):
            lesson_id = data.get('lessonId')
            if not admin or not lesson_access(db, lesson_id, user): bad('Нет доступа', 403)
            if action == 'updateLesson':
                journal_settings(db, lesson_id, data)
                fields = {'title': 'title', 'location': 'location', 'startsAt': 'starts_at', 'duration': 'duration',
                    'type': 'type', 'hasTest': 'has_test',
                    'outsidePenalty': 'outside_penalty', 'attemptPenalty': 'attempt_penalty'}
                for key, column in fields.items():
                    if key not in data: continue
                    value = data[key]
                    if key in ('title','location'):
                        value = text(value,180)
                        if not value: bad('Заполните название и место')
                    elif key == 'startsAt': value = timestamp(value, 'дата занятия')
                    elif key == 'type':
                        if value not in ('regular','olympiad'): bad('Неверный тип занятия')
                    elif key in ('hasTest','percentGrade'): value = int(bool(value))
                    else:
                        low, high = (15,480) if key == 'duration' else (0,100)
                        if isinstance(value,bool) or not isinstance(value,int) or not low <= value <= high: bad('Число вне допустимого диапазона')
                    db.execute(f'UPDATE lessons SET {column}=? WHERE id=?', (value,lesson_id))
            elif action in ('attendance','grade'):
                student_id = data.get('userId')
                if not row(db, 'SELECT 1 FROM effective_enrollments WHERE lesson_id=? AND user_id=?',lesson_id,student_id): bad('Ученик не записан')
                current = lesson_access(db, lesson_id, user)
                if action == 'grade' and data.get('gradeMode', current['grade_mode']) != current['grade_mode']:
                    bad('Режим оценивания изменён. Обновите страницу')
                if action == 'attendance':
                    if not current['attendance_enabled']:
                        bad('Учёт посещаемости отключён')
                    status = 'present' if data.get('status')=='present' else 'absent'
                    db.execute('''INSERT INTO attendance (lesson_id,user_id,status,arrived_at) VALUES (?,?,?,?) ON CONFLICT(lesson_id,user_id)
                        DO UPDATE SET status=excluded.status,arrived_at=excluded.arrived_at''',
                        (lesson_id,student_id,status,now() if status=='present' else None))
                elif current['grade_mode'] == 'none':
                    bad('Оценки отключены')
                elif current['grade_mode'] == 'school':
                    value = data.get('value')
                    if value is not None and value not in SCHOOL_MARKS:
                        bad('Выберите оценку из списка')
                    db.execute('''INSERT INTO school_grades VALUES (?,?,?,?) ON CONFLICT(lesson_id,user_id)
                        DO UPDATE SET value=excluded.value,comment=excluded.comment''',
                        (lesson_id, student_id, value, text(data.get('comment'),1000)))
                    notify(db, student_id, 'Обновлена оценка', current['title'], '/lesson/' + lesson_id)
                else:
                    db.execute('''INSERT INTO grades (lesson_id,user_id,value,comment) VALUES (?,?,?,?) ON CONFLICT(lesson_id,user_id)
                        DO UPDATE SET value=excluded.value,comment=excluded.comment''',
                        (lesson_id,student_id,integer(data.get('value'),0,100),text(data.get('comment'),1000)))
                    notify(db, student_id, 'Обновлена оценка', row(db, 'SELECT title FROM lessons WHERE id=?', lesson_id)['title'], '/lesson/' + lesson_id)
            else:
                pos = row(db,'SELECT COALESCE(MAX(position),0)+1 AS n FROM blocks WHERE lesson_id=?',lesson_id)['n']
                db.execute('INSERT INTO blocks (id,lesson_id,title,is_open,position) VALUES (?,?,?,?,?)',
                    (str(uuid4()),lesson_id,text(data.get('title'),180) or 'Новый блок',0,pos))
            return {'ok': True}
        if action in ('updateBlock','saveStep'):
            block = row(db, 'SELECT * FROM blocks WHERE id=?', data.get('blockId'))
            if not admin or not block or not lesson_access(db,block['lesson_id'],user): bad('Нет доступа',403)
            if action == 'updateBlock':
                opening = data.get('opensAt', block['opens_at']) or None
                closing = data.get('closesAt', block['closes_at']) or None
                if opening: opening = timestamp(opening, 'дата открытия')
                if closing: closing = timestamp(closing, 'дата закрытия')
                if opening and closing and closing <= opening: bad('Закрытие должно быть позже открытия')
                db.execute('UPDATE blocks SET title=?,is_open=?,opens_at=?,closes_at=?,accept_partial=? WHERE id=?',
                    (text(data.get('title'),180) or block['title'],int(bool(data.get('isOpen',block['is_open']))),opening,closing,int(bool(data.get('acceptPartial',block['accept_partial']))),block['id']))
                return {'ok': True}
            typ = data.get('type') if data.get('type') in ('text','manual','quiz','code','cpp','file') else 'text'
            title, content, answer = (text(data.get(k),n) for k,n in (('title',180),('content',20000),('answer',4000)))
            title = title or 'Новый шаг'
            tests = [{'input':text(t.get('input'),2000),'output':text(t.get('output'),2000)} for t in (data.get('tests') or [])[:20]]
            options = [text(x,300) for x in (data.get('options') or [])[:12]]
            options = [x for x in options if x]
            if typ == 'quiz' and (len(options)<2 or len(set(options))!=len(options) or answer not in options): bad('Добавьте варианты и правильный ответ')
            if typ in ('code','cpp') and not tests: bad('Добавьте хотя бы один проверочный пример')
            uid = data.get('id')
            if uid:
                if not row(db, 'SELECT id FROM steps WHERE id=? AND block_id=?',uid,block['id']): bad('Шаг не найден',404)
                db.execute('UPDATE steps SET type=?,title=?,content=?,answer=?,tests=?,options=? WHERE id=?',
                    (typ,title,content,answer,json.dumps(tests),json.dumps(options,ensure_ascii=False),uid))
            else:
                uid = str(uuid4())
                pos = row(db,'SELECT COALESCE(MAX(position),0)+1 AS n FROM steps WHERE block_id=?',block['id'])['n']
                db.execute('''INSERT INTO steps (id,block_id,type,title,content,answer,tests,options,position)
                    VALUES (?,?,?,?,?,?,?,?,?)''',(uid,block['id'],typ,title,content,answer,json.dumps(tests),json.dumps(options,ensure_ascii=False),pos))
            return {'ok': True, 'id': uid}
        if action == 'submit':
            step = step_access(db,data.get('stepId'),user)
            if not step or step['type'] not in ('manual','quiz','code','cpp'): bad('Задача недоступна',403)
            answer = text(data.get('answer'),20000)
            if step['closes_at'] and step['closes_at'] <= now(): bad('Приём решений завершён. Материалы доступны для просмотра.', 403)
            if not answer: bad('Введите ответ')
            protocol = []
            if step['type'] in ('code', 'cpp'):
                if 'protocol' in data:
                    bad('Обновите страницу. Протокол формирует только сервер.')
                if len(data['answer']) > 20000:
                    bad('До 20 000 символов')
                answer = data['answer']
                protocol = await judge.grade(user['id'], step['type'], answer, json.loads(step['tests'] or '[]'))
                db.execute('BEGIN IMMEDIATE')
                fresh = require_user(db, request)
                if fresh['id'] != user['id'] or step_access(db, step['id'], fresh) != step:
                    bad('Задание или доступ изменились. Обновите страницу.', 409)
            count = row(db,'SELECT COUNT(*) AS n FROM submissions WHERE step_id=? AND user_id=?',step['id'],user['id'])['n']
            lesson = row(db,'SELECT * FROM lessons WHERE id=?',step['lesson_id'])
            start = datetime.fromisoformat(timestamp(lesson['starts_at']).replace('Z','+00:00'))
            moment = datetime.now(timezone.utc)
            penalty = (lesson['outside_penalty'] if moment < start or moment > start+timedelta(minutes=lesson['duration']) else 0) + count*lesson['attempt_penalty']
            status, feedback = 'pending','Ожидает проверки преподавателя'
            if step['type']=='quiz':
                options=json.loads(step['options'] or '[]')
                if options and answer not in options: bad('Выберите один из вариантов')
                status = 'accepted' if answer.casefold()==step['answer'].strip().casefold() else 'rejected'
                feedback = 'Верно' if status=='accepted' else 'Неверный ответ'
            if protocol:
                feedback = f"Изолированная проверка: {sum(c['ok'] for c in protocol)} из {len(protocol)}. Ожидает преподавателя."
            if penalty: feedback+=f' · штраф {min(100,penalty)}%'
            db.execute('''INSERT INTO submissions (id,step_id,user_id,answer,status,feedback,attempt,created_at,penalty,protocol)
                VALUES (?,?,?,?,?,?,?,?,?,?)''',(str(uuid4()),step['id'],user['id'],answer,status,feedback,count+1,now(),min(100,penalty),json.dumps(protocol,ensure_ascii=False)))
            return {'ok':True,'status':status,'feedback':feedback}
        if action == 'review':
            if not admin: bad('Нет доступа',403)
            sub=row(db,'''SELECT s.*,t.type,b.lesson_id,b.accept_partial FROM submissions s JOIN steps t ON t.id=s.step_id
                JOIN blocks b ON b.id=t.block_id WHERE s.id=?''',data.get('id'))
            if not sub or not lesson_access(db,sub['lesson_id'],user): bad('Посылка не найдена',404)
            if data.get('accepted') and sub['type'] in ('code','cpp'):
                cases=json.loads(sub['protocol'] or '[]')
                if not cases or not all(c.get('origin') == 'vm1' for c in cases):
                    bad('Для зачёта старой посылки отправьте код повторно на изолированную проверку.')
                if cases and any(not c['ok'] for c in cases) and not sub['accept_partial']: bad('В блоке выключен зачёт частичных решений')
                if cases and not any(c['ok'] for c in cases): bad('Не пройден ни один тест')
            db.execute('UPDATE submissions SET status=?,feedback=? WHERE id=?',
                ('accepted' if data.get('accepted') else 'rejected',text(data.get('feedback'),2000),sub['id']))
            if sub['user_id'] != user['id']:
                notify(db, sub['user_id'], 'Решение проверено', 'Принято' if data.get('accepted') else 'Нужна доработка', '/lesson/' + sub['lesson_id'])
            return {'ok':True}
        bad('Неизвестное действие')


@app.post('/api/file')
async def upload(request: Request, stepId: str = Form(...), file: UploadFile = File(...)):
    origin(request)
    with database() as db:
        user = require_user(db,request)
        step = step_access(db,stepId,user)
        if not step or user['role']!='admin': bad('Нет доступа',403)
        if file.content_type not in ('application/pdf','image/png'): bad('Только PDF или PNG')
        contents = await file.read(10*1024*1024+1)
        if len(contents)>10*1024*1024: bad('Файл больше 10 МБ')
        key=str(uuid4())
        (FILES/key).write_bytes(contents)
        old=row(db,'SELECT file_key FROM steps WHERE id=?',stepId)
        db.execute('UPDATE steps SET file_key=?,file_name=? WHERE id=?',(key,(file.filename or 'file')[:180],stepId))
        if old and old['file_key']:
            (FILES/old['file_key']).unlink(missing_ok=True)
        return {'ok':True}


@app.get('/api/file')
def download(request: Request, step: str):
    with database() as db:
        user=require_user(db,request)
        current=step_access(db,step,user)
        if not current or not current['file_key']: bad('Файл не найден',404)
        path=FILES/Path(current['file_key']).name
        if not path.exists(): bad('Файл не найден',404)
        media='application/pdf' if path.read_bytes()[:4]==b'%PDF' else 'image/png'
        return FileResponse(path,media_type=media,filename=current['file_name'],content_disposition_type='inline')


@app.get('/signout-with-chatgpt')
def old_signout(request: Request):
    # Compatibility for the existing UI's sign-out navigation.
    response=Response(status_code=302,headers={'Location':'/'})
    response.delete_cookie(COOKIE)
    return response


@app.get('/signin-with-chatgpt')
def old_signin():
    return Response(status_code=302,headers={'Location':'/'})


from local_fastapi.extensions import install
install(app, globals())


if WEB.exists():
    app.mount('/assets',StaticFiles(directory=WEB/'assets'),name='assets')


@app.get('/cpp/{asset:path}')
@app.get('/python-runner.js')
def old_runner(asset: str = ''):
    return Response(status_code=410, headers={'Cache-Control':'no-store'})


@app.get('/favicon.svg')
def favicon():
    return FileResponse(WEB/'favicon.svg',media_type='image/svg+xml')


@app.get('/{path:path}')
def frontend(path: str):
    if not WEB.joinpath('index.html').exists():
        bad('Сначала соберите интерфейс: pnpm local:build',500)
    return FileResponse(WEB/'index.html',media_type='text/html',headers={
        'Cache-Control':'no-store', 'X-Content-Type-Options':'nosniff',
        'Content-Security-Policy':"worker-src 'none'; object-src 'none'; base-uri 'self'; connect-src 'self'"})


if __name__ == '__main__':
    import uvicorn
    uvicorn.run(app,host=os.environ.get('KLASS_HOST','127.0.0.1'),port=int(os.environ.get('KLASS_PORT','8000')))
