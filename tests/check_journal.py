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
 args=dict(lessonId=lid,userId=student)
 def journal():return srv.state(request(student),lesson=lid)['journal']
 denied(admin,'attendance',**args)
 denied(student,'grade',value='4',**args)
 denied(admin,'grade',value='6',**args)
 for mark in srv.SCHOOL_MARKS:
  send(admin,'grade',value=mark,comment='OK',**args)
  assert journal()[0]['value']==mark
  course=srv.state(request(student),course=cid)['journal'][0]
  assert course['marks'][0]['grade']==mark and course['schoolAverage']==int(mark[0])
 send(admin,'updateLesson',gradeMode='points',attendanceEnabled=True,**args)
 send(admin,'grade',value=86,**args)
 send(admin,'attendance',status='present',**args)
 assert journal()[0]['value']==86 and journal()[0]['status']=='present'
 send(admin,'updateLesson',gradeMode='none',attendanceEnabled=False,**args)
 assert not journal()
 denied(admin,'grade',value=85,**args)
 send(admin,'updateLesson',gradeMode='school',**args)
 assert journal()[0]['value']=='2-' and journal()[0]['status']==None
 send(admin,'grade',value=None,**args)
 assert journal()[0]['value']==None
 send(admin,'updateLesson',gradeMode='points',**args)
 assert journal()[0]['value']==86
 print('12 grades, permissions, course, hidden journal, migration OK')
