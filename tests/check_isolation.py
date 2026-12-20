import sys, tempfile, json, shutil
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from local_fastapi import server as srv
from starlette.requests import Request
def request(uid, data=None):
 async def receive():return {'type':'http.request','body':json.dumps(data).encode()}
 return Request({'type':'http','headers':[(b'cookie',('klass_session='+uid).encode())]},receive)
def send(uid, action, **data):
 try:srv.change(request(uid,dict(data,action=action))).send(None)
 except StopIteration as done:return done.value
def denied(*args,**kwargs):
 try:send(*args,**kwargs)
 except srv.HTTPException:return
 raise AssertionError('not blocked')
with tempfile.TemporaryDirectory() as d:
 srv.DATA=Path(d);srv.DB_PATH=srv.DATA/'klass.sqlite3'

 srv.migrate();srv.migrate()
 assert srv.health()['ok']
 admin,student='a'*64,'b'*64
 with srv.database() as db:
  for uid,role in [(admin,'admin'),(student,'student')]:
   db.execute('INSERT INTO users(id,role,first_name,middle_name,last_name,created_at) VALUES (?,?,?,?,?,?)',(uid,role,'A','B','C',srv.now()))
   db.execute('INSERT INTO sessions(token_hash,user_id,expires_at) VALUES (?,?,?)',(srv.hashlib.sha256(uid.encode()).hexdigest(),uid,'2099'))
 cid=send(admin,'createCourse',title='A')['id']
 lid=send(admin,'createLesson',courseId=cid,students=[student],startsAt=srv.now(),title='X',location='Y',attendanceEnabled=False,gradeMode='school')['id']
 from unittest.mock import patch
 from local_fastapi import judge
 send(admin, 'addBlock',lessonId=lid,title='Practice')
 bid=srv.state(request(admin),lesson=lid)['blocks'][0]['id']
 send(admin,'updateBlock',blockId=bid,isOpen=True)
 async def immediate(coro,timeout):
  assert timeout==100
  return await coro
 async def fake(addr,payload):
  obj=json.loads(payload)
  assert set(obj)=={'language','source','inputs'} and obj['inputs']==['42']
  assert addr=='192.0.2.20'
  return [{'output':'42\n','error':'','ms':10,'ok':False}]
 for lang in ('cpp','code'):
  sid=send(admin,'saveStep',type=lang,title='test',blockId=bid,tests=[{'input':'42','output':'42'}])['id']
  a={'stepId':sid,'answer':'example'}
  denied(student,'submit',protocol=[{'ok':True}],**a)
  with patch.object(judge,'endpoint',return_value=None):
   denied(student,'submit',**a)
  with patch.object(judge,'endpoint',return_value='192.0.2.20'), patch.object(judge,'remote',fake), patch.object(judge.asyncio,'wait_for',immediate):
   result=send(student,'submit',**a)
   assert result['status']=='pending'
   with srv.database() as db:
    rows=srv.rows(db,'SELECT * FROM submissions WHERE step_id=?',sid)
    assert len(rows)==1
    report=json.loads(rows[0]['protocol'])[0]
    assert report['ok'] is True and report['origin']=='vm1'
   send(admin,'review',id=rows[0]['id'],accepted=True)
   judge.active.add(student)
   denied(student,'submit',**a)
   judge.active.clear()
 assert not judge.compare([{'ok':True,'output':'wrong','ms':50,'error':''}],[{'output':'42'}])[0]['ok']
 for malformed in (None,[],[{}],[{'output':'x'*3001,'ms':1,'error':''}]):
  try: judge.compare(malformed,[{'output':'42'}])
  except ValueError: pass
  else: raise AssertionError('invalid reply accepted')
 print('Judge API (mock transport): authorization, fail-closed, server comparison, review OK')
