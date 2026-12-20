"""BrMiroslav course enrollment and private chat extensions."""
import html
import json
import time
from collections import OrderedDict
from html.parser import HTMLParser
from urllib.parse import urlsplit
from uuid import uuid4
from fastapi import Request, UploadFile, File, Form
from fastapi.responses import FileResponse

class RichText(HTMLParser):
    allowed = {'p','br','strong','b','em','i','u','s','ul','ol','li','blockquote','pre','code','a'}
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.plain = [], []
    def handle_starttag(self, tag, attrs):
        if tag not in self.allowed: return
        extra = ''
        if tag == 'a':
            href = dict(attrs).get('href', '')
            if urlsplit(href).scheme.lower() in ('http','https'):
                extra = ' href="'+html.escape(href, quote=True)+'" rel="noopener noreferrer" target="_blank"'
        self.parts.append('<'+tag+extra+'>')
    def handle_endtag(self, tag):
        if tag in self.allowed and tag != 'br': self.parts.append('</'+tag+'>')
    def handle_data(self, value):
        self.parts.append(html.escape(value)); self.plain.append(value)

def install(app, env):
    database, row, rows, require_user, bad, origin, now, text = [env[k] for k in ('database','row','rows','require_user','bad','origin','now','text')]
    WEB, FILES = env['WEB'], env['FILES']
    searches = OrderedDict()
    notify = env['notify']

    @app.middleware('http')
    async def private_headers(request, call_next):
        response = await call_next(request)
        if request.url.path.startswith('/api/'):
            response.headers['Cache-Control'] = 'no-store'
            response.headers['X-Content-Type-Options'] = 'nosniff'
        return response

    def course_exists(db, cid):
        if not row(db, 'SELECT id FROM courses WHERE id=?', cid): bad('Курс не найден',404)

    def people(db, ids):
        if not isinstance(ids,list) or len(ids)>50 or any(not isinstance(x,str) for x in ids): bad('Выберите до 50 участников')
        ids = list(dict.fromkeys(ids))
        for uid in ids:
            if not row(db,'SELECT id FROM users WHERE id=?',uid): bad('Пользователь не найден',404)
        return ids

    @app.get('/api/courses/catalog')
    def catalog(request: Request):
        with database() as db:
            u=require_user(db,request)
            return {'courses': rows(db, '''SELECT c.id,c.title,c.description,COUNT(l.id) AS lesson_count,
                EXISTS(SELECT 1 FROM course_members m WHERE m.course_id=c.id AND m.user_id=?) AS enrolled
                FROM courses c LEFT JOIN lessons l ON l.course_id=c.id GROUP BY c.id ORDER BY c.created_at DESC''',u['id'])}

    @app.post('/api/courses/{cid}/join')
    def join(cid: str, request: Request):
        origin(request)
        with database() as db:
            u=require_user(db,request); course_exists(db,cid)
            db.execute('INSERT OR IGNORE INTO course_members VALUES (?,?,?)',(cid,u['id'],now()))
            return {'ok':True}

    @app.get('/api/courses/{cid}/members')
    def members(cid: str, request: Request):
        with database() as db:
            u=require_user(db,request)
            if u['role']!='admin': bad('Нет доступа',403)
            course_exists(db,cid)
            return {'students':rows(db,"""SELECT u.id,u.first_name,u.middle_name,u.last_name,
                EXISTS(SELECT 1 FROM course_members m WHERE m.course_id=? AND m.user_id=u.id) AS enrolled
                FROM users u WHERE u.role='student' ORDER BY u.last_name,u.first_name""",cid)}

    @app.post('/api/courses/{cid}/members')
    async def set_members(cid: str, request: Request):
        origin(request); data=await request.json()
        with database() as db:
            u=require_user(db,request)
            if u['role']!='admin': bad('Нет доступа',403)
            course_exists(db,cid)
            ids=data.get('userIds')
            if not isinstance(ids,list) or len(ids)>500 or any(not isinstance(i,str) for i in ids): bad('Неверный список учеников')
            for uid in set(ids):
                if not row(db,"SELECT id FROM users WHERE id=? AND role='student'",uid): bad('Ученик не найден')
            # Additive operation avoids silently removing a concurrent self-enrollment.
            for uid in set(ids):
                inserted = db.execute('INSERT OR IGNORE INTO course_members VALUES (?,?,?)',(cid,uid,now())).rowcount
                if inserted:
                    notify(db, uid, 'Вы добавлены на курс', row(db, 'SELECT title FROM courses WHERE id=?', cid)['title'], '/course/' + cid)
            return {'ok':True}

    def room_visible(db, rid, u):
        # A student never receives identities/messages of another student, even in legacy groups.
        return u['role']=='admin' or not row(db,'''SELECT 1 FROM chat_members m JOIN users u ON u.id=m.user_id WHERE m.room_id=? AND u.role='student' AND u.id!=?''',rid,u['id'])

    def room_access(db, rid, u):
        room=row(db,'''SELECT r.* FROM chat_rooms r JOIN chat_members m ON m.room_id=r.id WHERE r.id=? AND m.user_id=?''',rid,u['id'])
        if not room or not room_visible(db, rid, u): bad('Переписка недоступна',404)
        return room

    @app.get('/api/chat/search')
    def search(request: Request, q: str=''):
        with database() as db:
            u=require_user(db,request)
            q=' '.join(q.split()).casefold()
            if len(q)<3: return {'users':[]}
            if len(q)>100: bad('Слишком длинный запрос')
            moment=time.monotonic(); previous=searches.get(u['id'],0)
            if moment-previous<0.25: bad('Подождите перед следующим поиском',429)
            searches[u['id']]=moment; searches.move_to_end(u['id'])
            if len(searches)>10000: searches.popitem(last=False)
            # SQLite lower() does not handle Cyrillic. Compare Unicode casefold via UDF.
            db.create_function('name_match',3,lambda a,b,c: int(all(token in f'{a} {b} {c}'.casefold() for token in q.split())))
            return {'users':rows(db,'''SELECT id,first_name,middle_name,last_name FROM users
                WHERE id!=? AND (? OR role='admin') AND name_match(last_name,first_name,middle_name)=1 ORDER BY last_name,first_name LIMIT 20''',u['id'],u['role']=='admin')}

    @app.get('/api/chat/rooms')
    def rooms(request: Request):
        with database() as db:
            u=require_user(db,request)
            result=rows(db,'''SELECT r.*,COALESCE((SELECT MAX(seq) FROM chat_messages WHERE room_id=r.id),0) AS latest
                FROM chat_rooms r JOIN chat_members m ON m.room_id=r.id WHERE m.user_id=? ORDER BY latest DESC,r.created_at DESC''',u['id'])
            result=[r for r in result if room_visible(db,r['id'],u)]
            for r in result:
                r['members']=rows(db,'''SELECT u.id,u.first_name,u.middle_name,u.last_name FROM users u
                    JOIN chat_members m ON m.user_id=u.id WHERE m.room_id=?''',r['id'])
            return {'rooms':result}

    @app.post('/api/chat/rooms')
    async def create_room(request: Request):
        origin(request); data=await request.json()
        with database() as db:
            u=require_user(db,request)
            ids=people(db,data.get('userIds',[])); ids=list(dict.fromkeys([u['id']]+ids))
            if sum(bool(row(db,"SELECT 1 FROM users WHERE id=? AND role='student'",uid)) for uid in ids)>1:
                bad('Переписка не может объединять разных учеников',403)
            kind=data.get('kind'); title=text(data.get('title'),100)
            if kind=='direct':
                if len(ids)!=2: bad('Выберите одного собеседника')
                direct=json.dumps(sorted(ids))
                found=row(db,'SELECT id FROM chat_rooms WHERE direct_key=?',direct)
                if found: return found
            elif kind=='group':
                if len(ids)<3: bad('В группе должно быть минимум три участника, включая вас')
                if not title: bad('Введите название группы')
                direct=None
            else: bad('Неверный тип переписки')
            rid=str(uuid4())
            db.execute('INSERT OR IGNORE INTO chat_rooms VALUES (?,?,?,?,?,?)',(rid,kind,title,direct,u['id'],now()))
            if direct:
                rid=row(db,'SELECT id FROM chat_rooms WHERE direct_key=?',direct)['id']
            db.executemany('INSERT OR IGNORE INTO chat_members VALUES (?,?)',[(rid,uid) for uid in ids])
            return {'id':rid}

    @app.get('/api/chat/rooms/{rid}/messages')
    def messages(rid: str, request: Request, after: int=0, before: int=0):
        with database() as db:
            u=require_user(db,request); room_access(db,rid,u)
            if after:
                result=rows(db,'''SELECT m.*,u.first_name,u.last_name,u.middle_name FROM chat_messages m JOIN users u ON u.id=m.sender_id
                    WHERE room_id=? AND seq>? ORDER BY seq LIMIT 50''',rid,after)
            else:
                result=rows(db,'''SELECT m.*,u.first_name,u.last_name,u.middle_name FROM chat_messages m JOIN users u ON u.id=m.sender_id
                    WHERE room_id=? AND (?=0 OR seq<?) ORDER BY seq DESC LIMIT 50''',rid,before,before)[::-1]
            for m in result:
                m['files']=rows(db,'SELECT id,name,mime,size FROM chat_files WHERE message_id=?',m['id'])
            return {'messages':result}

    @app.post('/api/chat/rooms/{rid}/messages')
    async def send_message(rid: str, request: Request):
        origin(request); data=await request.json()
        raw=data.get('body',''); ids=data.get('fileIds',[]); client=data.get('clientId')
        if not isinstance(raw,str) or len(raw)>20000: bad('Сообщение слишком длинное')
        if not isinstance(ids,list) or len(ids)>6 or any(not isinstance(i,str) for i in ids): bad('Можно прикрепить до 6 файлов')
        if not isinstance(client,str) or not 8<=len(client)<=100: bad('Неверный идентификатор сообщения')
        parsed=RichText()
        try: parsed.feed(raw)
        except ValueError: bad('Некорректный текст')
        body=''.join(parsed.parts)
        if not ''.join(parsed.plain).strip() and not ids: bad('Введите текст или прикрепите файл')
        with database() as db:
            u=require_user(db,request); room_access(db,rid,u)
            existing=row(db,'SELECT id,room_id FROM chat_messages WHERE sender_id=? AND client_id=?',u['id'],client)
            if existing:
                if existing['room_id']!=rid: bad('Идентификатор уже использован',409)
                return {'id':existing['id']}
            for fid in set(ids):
                if not row(db,'SELECT id FROM chat_files WHERE id=? AND room_id=? AND owner_id=? AND message_id IS NULL',fid,rid,u['id']): bad('Вложение недоступно',403)
            mid=str(uuid4())
            db.execute('INSERT INTO chat_messages (id,room_id,sender_id,body,client_id,created_at) VALUES (?,?,?,?,?,?)',(mid,rid,u['id'],body,client,now()))
            db.executemany('UPDATE chat_files SET message_id=? WHERE id=?',[(mid,fid) for fid in set(ids)])
            room = row(db, 'SELECT kind,title FROM chat_rooms WHERE id=?', rid)
            sender = ' '.join([u['first_name'], u['last_name']])
            for member in rows(db, 'SELECT user_id FROM chat_members WHERE room_id=? AND user_id!=?', rid, u['id']):
                notify(db, member['user_id'], sender, room['title'] if room['kind']=='group' else 'Новое сообщение', '/chat?room=' + rid)

            return {'id':mid}

    @app.post('/api/chat/rooms/{rid}/files')
    async def upload_file(rid: str, request: Request, file: UploadFile=File(...)):
        origin(request)
        with database() as db:
            u=require_user(db,request); room_access(db,rid,u)
            pending=row(db,'SELECT COUNT(*) AS n FROM chat_files WHERE owner_id=? AND message_id IS NULL',u['id'])['n']
            if pending>=30: bad('Слишком много неотправленных вложений. Удалите лишние.')
        data=await file.read(50*1024*1024+1)
        if not data or len(data)>50*1024*1024: bad('Размер файла: от 1 байта до 50 МБ')
        mime=None
        if data.startswith(b'\x89PNG\r\n\x1a\n'): mime='image/png'
        elif data.startswith(b'\xff\xd8\xff'): mime='image/jpeg'
        elif data[:6] in (b'GIF87a',b'GIF89a'): mime='image/gif'
        elif data[:4]==b'RIFF' and data[8:12]==b'WEBP': mime='image/webp'
        elif data[4:8]==b'ftyp' and data[8:12] in (b'isom',b'iso2',b'mp41',b'mp42',b'avc1',b'M4V '): mime='video/mp4'
        elif data.startswith(b'\x1a\x45\xdf\xa3') and b'webm' in data[:4096]: mime='video/webm'
        if not mime: bad('Поддерживаются JPG, PNG, GIF, WebP, MP4 и WebM')
        fid=str(uuid4()); path=FILES/('chat-'+fid)
        try:
            path.write_bytes(data)
            with database() as db:
                u=require_user(db,request); room_access(db,rid,u)
                db.execute('INSERT INTO chat_files VALUES (?,?,?,?,?,?,?,?)',(fid,rid,u['id'],None,text(file.filename,180) or 'Вложение',mime,len(data),now()))
        except Exception:
            path.unlink(missing_ok=True); raise
        return {'id':fid,'name':text(file.filename,180),'mime':mime,'size':len(data)}

    @app.delete('/api/chat/files/{fid}')
    def discard_file(fid: str, request: Request):
        origin(request)
        with database() as db:
            u=require_user(db,request)
            f=row(db,'SELECT * FROM chat_files WHERE id=? AND owner_id=? AND message_id IS NULL',fid,u['id'])
            if not f: bad('Вложение недоступно',404)
            db.execute('DELETE FROM chat_files WHERE id=?',(fid,))
        (FILES/('chat-'+f['id'])).unlink(missing_ok=True)
        return {'ok':True}

    @app.get('/api/chat/files/{fid}')
    def get_file(fid: str, request: Request):
        with database() as db:
            u=require_user(db,request); f=row(db,'SELECT * FROM chat_files WHERE id=?',fid)
            if not f: bad('Файл не найден',404)
            room_access(db,f['room_id'],u)
            if not f['message_id'] and f['owner_id']!=u['id']: bad('Файл не найден',404)
            path=FILES/('chat-'+f['id'])
            if not path.exists(): bad('Файл не найден',404)
            return FileResponse(path,media_type=f['mime'],filename=f['name'],content_disposition_type='inline',headers={'Content-Security-Policy':"default-src 'none'; sandbox"})

    @app.get('/api/notifications')
    def notifications(request: Request):
        with database() as db:
            u=require_user(db,request)
            db.create_function('visible_notification',1,lambda href: int(not href.startswith('/chat?room=') or room_visible(db,href.split('=',1)[1],u)))
            return {'items': rows(db, 'SELECT id,title,body,href,created_at,read_at FROM notifications WHERE user_id=? AND visible_notification(href) ORDER BY (read_at IS NULL) DESC,created_at DESC,rowid DESC LIMIT 50', u['id']),
                'unread': row(db, 'SELECT COUNT(*) AS n FROM notifications WHERE user_id=? AND read_at IS NULL AND visible_notification(href)', u['id'])['n']}

    @app.post('/api/notifications/read')
    async def read_notifications(request: Request):
        origin(request); data=await request.json()
        ids=data.get('ids')
        if not isinstance(ids,list) or len(ids)>50 or any(not isinstance(i,str) for i in ids): bad('Неверный список уведомлений')
        with database() as db:
            u=require_user(db,request)
            db.executemany('UPDATE notifications SET read_at=? WHERE id=? AND user_id=? AND read_at IS NULL', [(now(),i,u['id']) for i in ids])
            return {'ok':True}

    @app.get('/')
    @app.get('/chat')
    def portal():
        return FileResponse(WEB/'portal.html',headers={'Cache-Control':'no-store'})
