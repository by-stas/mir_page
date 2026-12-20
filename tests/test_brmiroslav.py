import importlib
import io
import sqlite3
import sys
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from local_fastapi import server

@pytest.fixture()
def setup(tmp_path,monkeypatch):
    monkeypatch.setattr(server,'DATA',tmp_path)
    monkeypatch.setattr(server,'DB_PATH',tmp_path/'klass.sqlite3')
    monkeypatch.setattr(server,'FILES',tmp_path/'files')
    # Reinstall into a fresh app so closed-over file paths are isolated too.
    from fastapi import FastAPI
    from local_fastapi.extensions import install
    app=FastAPI(lifespan=server.lifespan)
    app.exception_handler(server.HTTPException)(server.errors)
    for route in server.app.routes:
        if getattr(route,'path','') in ('/api/account','/api/account/me','/api/state'):
            app.router.routes.append(route)
    install(app,vars(server))
    with TestClient(app) as admin:
        def register(first):
            client=TestClient(app)
            r=client.post('/api/account',json={'action':'register','firstName':first,'lastName':'Тестов','middleName':'Проверочный','password':'Test-password-123'})
            assert r.status_code==200,r.text
            return client,client.get('/api/account/me').json()['user']
        admin,au=register('Администратор')
        alice,a=register('Алиса');bob,b=register('Борис');outsider,o=register('Чужой')
        yield admin,alice,bob,outsider,au,a,b,o

def course(admin):
    r=admin.post('/api/state',json={'action':'createCourse','title':'Алгоритмы','description':'Тестовый курс'})
    assert r.status_code==200,r.text
    return r.json()['id']

def lesson(admin,cid=None):
    r=admin.post('/api/state',json={'action':'createLesson','title':'Пустое занятие','location':'Онлайн','startsAt':'2026-11-02T12:00:00Z','duration':60,'courseId':cid,'students':[]})
    assert r.status_code==200,r.text
    return r.json()['id']

def test_empty_course_enrollment_and_future_lessons(setup):
    admin,a,b,o,au,ua,ub,uo=setup
    cid=course(admin)
    assert a.get('/api/state',params={'course':cid}).status_code==403
    assert a.get('/api/courses/catalog').json()['courses'][0]['enrolled']==0
    assert a.post(f'/api/courses/{cid}/join').status_code==200
    assert a.post(f'/api/courses/{cid}/join').status_code==200
    assert a.get('/api/state',params={'course':cid}).status_code==200
    lid=lesson(admin,cid)
    assert a.get('/api/state',params={'lesson':lid}).status_code==200
    assert o.get('/api/state',params={'lesson':lid}).status_code==404
    assert admin.post('/api/state',json={'action':'addBlock','lessonId':lid,'title':'Закрытый блок'}).status_code==200
    block=admin.get('/api/state',params={'lesson':lid}).json()['blocks'][0]
    assert a.get('/api/state',params={'lesson':lid}).json()['blocks']==[]
    assert admin.post('/api/state',json={'action':'updateBlock','blockId':block['id'],'title':'Открытый блок','isOpen':True,'opensAt':'2999-01-01T00:00:00Z'}).status_code==200
    assert a.get('/api/state',params={'lesson':lid}).json()['blocks']==[]
    assert admin.post('/api/state',json={'action':'updateBlock','blockId':block['id'],'title':'Открытый блок','isOpen':True,'opensAt':None}).status_code==200
    assert len(a.get('/api/state',params={'lesson':lid}).json()['blocks'])==1
    assert len(admin.get('/api/state',params={'course':cid}).json()['journal'])==1
    assert admin.post(f'/api/courses/{cid}/members',json={'userIds':[ub['id']]}).status_code==200
    assert b.get('/api/state',params={'lesson':lid}).status_code==200
    assert a.get(f'/api/courses/{cid}/members').status_code==403
    assert o.post(f'/api/courses/{cid}/members',json={'userIds':[uo['id']]}).status_code==403
    assert admin.post('/api/state',json={'action':'attendance','lessonId':lid,'userId':ub['id'],'status':'present'}).status_code==200
    assert len(admin.get('/api/state',params={'lesson':lid}).json()['journal'])==2
    assert len(a.get('/api/state',params={'lesson':lid}).json()['journal'])==1
    assert len(a.get('/api/state').json()['courses'])==1
    # A standalone lesson can be attached later; course membership grants access dynamically.
    other=lesson(admin)
    assert a.get('/api/state',params={'lesson':other}).status_code==404
    assert admin.post('/api/state',json={'action':'setCourseLessons','courseId':cid,'lessonIds':[lid,other]}).status_code==200
    assert a.get('/api/state',params={'lesson':other}).status_code==200
    # Moving out does not create permanent copies of inherited memberships.
    admin.post('/api/state',json={'action':'setCourseLessons','courseId':cid,'lessonIds':[lid]})
    assert a.get('/api/state',params={'lesson':other}).status_code==404

def test_chat_search_groups_privacy_and_sanitization(setup):
    admin,a,b,o,au,ua,ub,uo=setup
    # This chat scenario now uses a staff recipient; students cannot contact peers.
    with server.database() as db: db.execute("UPDATE users SET role='admin' WHERE id=?",(ub['id'],))
    assert a.get('/api/chat/search').json()=={'users':[]}
    assert a.get('/api/chat/search?q=Бо').json()=={'users':[]}
    result=a.get('/api/chat/search?q=БОРИС').json()['users']
    assert len(result)==1 and result[0]['id']==ub['id']
    assert 'password_hash' not in result[0]
    payload={'kind':'direct','userIds':[ub['id']]}
    rid=a.post('/api/chat/rooms',json=payload).json()['id']
    assert a.post('/api/chat/rooms',json=payload).json()['id']==rid
    assert b.post('/api/chat/rooms',json={'kind':'direct','userIds':[ua['id']]}).json()['id']==rid
    assert o.get('/api/chat/rooms').json()['rooms']==[]
    assert o.get(f'/api/chat/rooms/{rid}/messages').status_code==404
    msg={'body':'<b>Привет</b><img src=x onerror=alert(1)><a href="javascript:alert(1)">ссылка</a><script>alert(1)</script>','fileIds':[],'clientId':'test-message-1'}
    assert o.post(f'/api/chat/rooms/{rid}/messages',json=msg).status_code==404
    sent=a.post(f'/api/chat/rooms/{rid}/messages',json=msg);assert sent.status_code==200,sent.text
    assert a.post(f'/api/chat/rooms/{rid}/messages',json=msg).json()==sent.json()
    data=b.get(f'/api/chat/rooms/{rid}/messages').json()['messages']
    assert len(data)==1
    assert '<b>Привет</b>' in data[0]['body']
    assert all(x not in data[0]['body'] for x in ('<script','<img','javascript:','onerror'))
    assert a.post('/api/chat/rooms',json={'kind':'group','title':'Группа','userIds':[ub['id']]}).status_code==400
    group=a.post('/api/chat/rooms',json={'kind':'group','title':'Наша группа','userIds':[ub['id'],au['id']]}).json()['id']
    assert admin.get(f'/api/chat/rooms/{group}/messages').status_code==200
    assert o.get(f'/api/chat/rooms/{group}/messages').status_code==404
    # Admin role alone does not confer chat access.
    assert admin.get(f'/api/chat/rooms/{rid}/messages').status_code==404
    assert a.post(f'/api/chat/rooms/{rid}/messages',json=msg,headers={'Origin':'https://evil.example'}).status_code==403

def test_attachments_and_pagination(setup):
    admin,a,b,o,au,ua,ub,uo=setup
    # This chat scenario now uses a staff recipient; students cannot contact peers.
    with server.database() as db: db.execute("UPDATE users SET role='admin' WHERE id=?",(ub['id'],))
    rid=a.post('/api/chat/rooms',json={'kind':'direct','userIds':[ub['id']]}).json()['id']
    import base64
    png=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=')
    f=a.post(f'/api/chat/rooms/{rid}/files',files={'file':('image.png',png,'image/png')})
    assert f.status_code==200,f.text
    fid=f.json()['id']
    assert b.get('/api/chat/files/'+fid).status_code==404
    assert o.get('/api/chat/files/'+fid).status_code==404
    assert b.post(f'/api/chat/rooms/{rid}/messages',json={'body':'','fileIds':[fid],'clientId':'steal-file-id'}).status_code==403
    r=a.post(f'/api/chat/rooms/{rid}/messages',json={'body':'','fileIds':[fid],'clientId':'attach-image-id'})
    assert r.status_code==200,r.text
    assert b.get('/api/chat/files/'+fid).content==png
    assert a.delete('/api/chat/files/'+fid).status_code==404
    assert a.post(f'/api/chat/rooms/{rid}/files',files={'file':('fake.png',b'<svg onload=alert(1)>','image/png')}).status_code==400
    for i in range(54):
        assert a.post(f'/api/chat/rooms/{rid}/messages',json={'body':str(i),'clientId':'pagination-'+str(i)}).status_code==200
    latest=b.get(f'/api/chat/rooms/{rid}/messages').json()['messages']
    assert len(latest)==50
    older=b.get(f'/api/chat/rooms/{rid}/messages?before='+str(latest[0]['seq'])).json()['messages']
    assert len(older)==5
    after=b.get(f'/api/chat/rooms/{rid}/messages?after='+str(older[-1]['seq'])).json()['messages']
    assert len(after)==50

def test_notifications_events_ownership_and_read_state(setup):
    admin,a,b,o,au,ua,ub,uo=setup
    # This chat scenario now uses a staff recipient; students cannot contact peers.
    with server.database() as db: db.execute("UPDATE users SET role='admin' WHERE id=?",(ub['id'],))
    assert a.get('/api/notifications').json()=={'items':[],'unread':0}
    cid=course(admin)
    for _ in range(2):
        assert admin.post(f'/api/courses/{cid}/members',json={'userIds':[ua['id']]}).status_code==200
    n=a.get('/api/notifications').json()
    assert n['unread']==1 and n['items'][0]['title']=='Вы добавлены на курс'
    nid=n['items'][0]['id']
    assert b.post('/api/notifications/read',json={'ids':[nid]}).status_code==200
    assert a.get('/api/notifications').json()['unread']==1
    assert a.post('/api/notifications/read',json={'ids':[nid]}).status_code==200
    assert a.get('/api/notifications').json()['unread']==0
    lid=lesson(admin,cid)
    assert a.get('/api/notifications').json()['unread']==1
    assert o.get('/api/notifications').json()['items']==[]
    assert admin.post('/api/state',json={'action':'grade','lessonId':lid,'userId':ua['id'],'value':90}).status_code==200
    assert a.get('/api/notifications').json()['unread']==2
    rid=b.post('/api/chat/rooms',json={'kind':'direct','userIds':[ua['id']]}).json()['id']
    for _ in range(2):
        assert b.post(f'/api/chat/rooms/{rid}/messages',json={'body':'Привет','clientId':'notify-once-only'}).status_code==200
    n=a.get('/api/notifications').json()
    assert n['unread']==3
    assert n['items'][0]['href']=='/chat?room='+rid
    assert b.get('/api/notifications').json()['unread']==0
    assert a.post('/api/notifications/read',json={'ids':[i['id'] for i in n['items']]}).status_code==200
    assert a.get('/api/notifications').json()['unread']==0
    assert a.post('/api/notifications/read',json={'ids':[nid]},headers={'Origin':'https://evil.example'}).status_code==403

def test_metadata_deadlines_final_grades_and_privacy(setup,monkeypatch):
    admin,a,b,o,au,ua,ub,uo=setup
    cid=course(admin); lid=lesson(admin,cid)
    for client in (a,b): assert client.post(f'/api/courses/{cid}/join').status_code==200
    def change(**payload): return admin.post('/api/state',json=payload)
    assert change(action='updateLesson',lessonId=lid,percentGrade=True,outsidePenalty=12,attemptPenalty=3).status_code==200
    assert change(action='updateLesson',lessonId=lid,title='Новое название',location='Кабинет 7',startsAt='2026-11-08T15:00:00+03:00',duration=90,type='olympiad',hasTest=True).status_code==200
    current=admin.get('/api/state',params={'lesson':lid}).json()['lesson']
    assert current['starts_at']=='2026-11-08T12:00:00.000Z'
    assert (current['percent_grade'],current['outside_penalty'],current['attempt_penalty'])==(1,12,3)
    assert change(action='updateLesson',lessonId=lid,duration=0).status_code==400
    assert change(action='updateLesson',lessonId=lid,startsAt='bad').status_code==400
    assert a.post('/api/state',json={'action':'updateLesson','lessonId':lid,'title':'forged'}).status_code==403
    assert change(action='updateCourse',courseId=cid,title='Обновлённый курс',description='Описание').status_code==200
    assert a.post('/api/state',json={'action':'updateCourse','courseId':cid,'title':'bad'}).status_code==403
    assert change(action='addBlock',lessonId=lid,title='Материалы').status_code==200
    bid=admin.get('/api/state',params={'lesson':lid}).json()['blocks'][0]['id']
    assert change(action='updateBlock',blockId=bid,isOpen=True,opensAt='2020-01-01T00:00:00Z',closesAt='2026-11-08T15:00:00+03:00').status_code==200
    assert change(action='updateBlock',blockId=bid,closesAt='2019-01-01T00:00:00Z').status_code==400
    assert change(action='updateBlock',blockId=bid,closesAt='bad').status_code==400
    ids=[]
    for typ in ('manual','quiz','code','cpp'):
        r=change(action='saveStep',blockId=bid,type=typ,title=typ,content='Условие',options=['да','нет'],answer='да',tests=[{'input':'1','output':'1'}])
        assert r.status_code==200;ids.append(r.json()['id'])
    monkeypatch.setattr(server,'now',lambda:'2026-11-08T11:59:59.999Z')
    assert a.post('/api/state',json={'action':'submit','stepId':ids[0],'answer':'before'}).status_code==200
    monkeypatch.setattr(server,'now',lambda:'2026-11-08T12:00:00.000Z')
    for sid in ids:
        assert a.post('/api/state',json={'action':'submit','stepId':sid,'answer':'да','protocol':[]}).status_code==403
    detail=a.get('/api/state',params={'lesson':lid}).json()
    assert len(detail['steps'])==4 and len(detail['blocks'])==1
    assert all(i['id']==ua['id'] for i in detail['members']+detail['journal'])
    assert ub['id'] not in str(detail) and ub['first_name'] not in str(detail)
    assert change(action='updateBlock',blockId=bid,closesAt=None).status_code==200
    assert a.post('/api/state',json={'action':'submit','stepId':ids[0],'answer':'reopened'}).status_code==200
    for uid,value in [(ua['id'],0),(ub['id'],97)]: assert change(action='finalGrade',courseId=cid,userId=uid,value=value,comment='Итог').status_code==200
    own=a.get('/api/state',params={'course':cid}).json()
    assert len(own['finalGrades'])==1 and own['finalGrades'][0]['value']==0
    assert ub['id'] not in str(own) and ub['first_name'] not in str(own)
    assert len(admin.get('/api/state',params={'course':cid}).json()['finalGrades'])==2
    assert change(action='finalGrade',courseId=cid,userId=uo['id'],value=50).status_code==400
    assert change(action='finalGrade',courseId=cid,userId=ua['id'],value=101).status_code==400
    assert b.post('/api/state',json={'action':'finalGrade','courseId':cid,'userId':ua['id'],'value':100}).status_code==403
    assert change(action='finalGrade',courseId=cid,userId=ua['id'],value=None).status_code==200
    assert a.get('/api/state',params={'course':cid}).json()['finalGrades'][0]['value'] is None

def test_student_chat_isolation_including_legacy_rooms(setup):
    admin,a,b,o,au,ua,ub,uo=setup
    assert a.get('/api/chat/search?q=Борис').json()['users']==[]
    assert a.post('/api/chat/rooms',json={'kind':'direct','userIds':[ub['id']]}).status_code==403
    assert admin.post('/api/chat/rooms',json={'kind':'group','title':'Все ученики','userIds':[ua['id'],ub['id']]}).status_code==403
    # Simulate a group made before the privacy policy changed, with a stored notification.
    with server.database() as db:
        db.execute("INSERT INTO chat_rooms VALUES ('legacy','group','Борис и Алиса',NULL,?,?)",(au['id'],server.now()))
        for uid in (au['id'],ua['id'],ub['id']): db.execute("INSERT INTO chat_members VALUES ('legacy',?)",(uid,))
        server.notify(db,ua['id'],'Борис','Личные сведения','/chat?room=legacy')
    assert a.get('/api/chat/rooms').json()['rooms']==[]
    assert a.get('/api/chat/rooms/legacy/messages').status_code==404
    assert a.post('/api/chat/rooms/legacy/messages',json={'body':'test','clientId':'legacy-test-01'}).status_code==404
    assert a.get('/api/notifications').json()=={'items':[],'unread':0}
    assert admin.get('/api/chat/rooms/legacy/messages').status_code==200
    assert a.post('/api/chat/rooms',json={'kind':'direct','userIds':[au['id']]}).status_code==200
