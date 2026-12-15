from contextlib import contextmanager
import os, sqlite3, secrets, io, base64, calendar, threading
from pathlib import Path
from datetime import datetime,date,time
from zoneinfo import ZoneInfo
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel
from cryptography.fernet import Fernet
from openpyxl import Workbook
import cv2,numpy as np
app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
root=Path(__file__).parent
names={str(i): f'Demo {i}' for i in range(1,6)}
data=Path(os.environ.get('DATA_DIR',str(root/'data'))); data.mkdir(parents=True,exist_ok=True)
lock=threading.RLock()
@contextmanager
def db():
 c=sqlite3.connect(data/'attendance.db'); c.execute('create table if not exists marks (employee text, day text, in_time text, out_time text, primary key(employee,day))'); c.execute('create table if not exists templates (employee text, vector blob)')
 try:
  with c: yield c
 finally: c.close()

def auth(r,admin=True):
 key=os.environ.get('ADMIN_PASSWORD' if admin else 'KIOSK_PASSWORD',''); supplied=r.headers.get('X-Admin' if admin else 'X-Kiosk','')
 if len(key)<10 or not secrets.compare_digest(key.encode(),supplied.encode()): raise HTTPException(401,'Unauthorized')
def employee(e):
 if e not in names: raise HTTPException(404,'Unknown employee')
def now(): return datetime.now(ZoneInfo('Asia/Kolkata'))
def cipher():
 try: return Fernet(os.environ['FACE_KEY'].encode())
 except Exception: raise HTTPException(503,'Face encryption key not configured')
def vector(image):
 try:
  if len(image)>3000000: raise ValueError()
  im=cv2.imdecode(np.frombuffer(base64.b64decode(image.split(',',1)[1],validate=True),np.uint8),cv2.IMREAD_COLOR)
  if im is None or max(im.shape[:2])>1600: raise ValueError()
 except Exception: raise HTTPException(400,'Invalid image')
 try:
  detector=cv2.FaceDetectorYN.create(str(root/'models/yunet.onnx'),'',(im.shape[1],im.shape[0]))
  recognizer=cv2.FaceRecognizerSF.create(str(root/'models/sface.onnx'),'')
 except cv2.error: raise HTTPException(503,'Face models not installed')
 _,faces=detector.detect(im)
 if faces is None or len(faces)!=1: raise HTTPException(400,'Exactly one face required')
 v=recognizer.feature(recognizer.alignCrop(im,faces[0])).flatten(); return (v/np.linalg.norm(v)).astype('float32')
class Manual(BaseModel):
 employee_id:str; action:str
class Scan(BaseModel):
 action:str; image:str
class Enroll(BaseModel):
 employee_id:str; consent:bool; image:str
@app.get('/')
def home(): return FileResponse(root/'index.html')
@app.get('/health')
def health(): return {'status':'ok'}
@app.get('/api/employees')
def employees(r:Request):
 auth(r)
 with db() as c: counts=dict(c.execute('select employee,count(*) from templates group by employee'))
 return [{'id':e,'name':n,'samples':counts.get(e,0)} for e,n in names.items()]
@app.get('/api/today')
def today(r:Request):
 auth(r)
 with db() as c: rows={e:(i,o) for e,i,o in c.execute('select employee,in_time,out_time from marks where day=?',(now().date().isoformat(),))}
 return [{'name':n,'in_time':rows.get(e,(None,None))[0],'out_time':rows.get(e,(None,None))[1]} for e,n in names.items()]
def mark(e,a):
 employee(e); t=now(); day=t.date().isoformat(); stamp=t.strftime('%H:%M:%S')
 with lock,db() as c:
  row=c.execute('select in_time,out_time from marks where employee=? and day=?',(e,day)).fetchone()
  if a=='in' and not row: c.execute('insert into marks values (?,?,?,null)',(e,day,stamp))
  elif a=='out' and row and not row[1]: c.execute('update marks set out_time=? where employee=? and day=?',(stamp,e,day))
  else: raise HTTPException(409,'Invalid or duplicate attendance action')
 return {'name':names[e],'action':a,'time':stamp,'excel_synced':False}
@app.post('/api/manual')
def manual(p:Manual,r:Request): auth(r); return mark(p.employee_id,p.action)
@app.post('/api/enroll')
def enroll(p:Enroll,r:Request):
 auth(r); employee(p.employee_id)
 if not p.consent: raise HTTPException(400,'Consent required')
 v=vector(p.image); enc=cipher().encrypt(v.tobytes())
 with lock,db() as c:
  count=c.execute('select count(*) from templates where employee=?',(p.employee_id,)).fetchone()[0]
  if count>=5: raise HTTPException(409,'Five samples already saved')
  c.execute('insert into templates values (?,?)',(p.employee_id,enc))
 return {'samples':count+1}
@app.delete('/api/templates/{e}')
def delete(e:str,r:Request):
 auth(r); employee(e)
 with lock,db() as c: c.execute('delete from templates where employee=?',(e,))
 return {'ok':True}
@app.post('/api/mark')
def scan(p:Scan,r:Request):
 auth(r,False); v=vector(p.image); f=cipher(); scores={}
 with db() as c:
  for e,b in c.execute('select employee,vector from templates'):
   s=float(v@np.frombuffer(f.decrypt(b),dtype='float32')); scores[e]=max(scores.get(e,-1),s)
 ranked=sorted(scores,key=scores.get,reverse=True)
 if not ranked or scores[ranked[0]]<.5 or (len(ranked)>1 and scores[ranked[0]]-scores[ranked[1]]<.08): raise HTTPException(403,'Face not confidently matched; ask admin')
 return mark(ranked[0],p.action)
@app.get('/api/report/{year}')
def report(year:int,r:Request):
 auth(r)
 if not 2000<=year<=2100: raise HTTPException(400,'Invalid year')
 with db() as c: rows={(e,d):(i,o) for e,d,i,o in c.execute('select * from marks where day like ?',(str(year)+'-%',))}
 w=Workbook(); w.remove(w.active)
 for m in range(1,13):
  s=w.create_sheet(calendar.month_name[m]); s.append(['Date','Employee ID','Employee','Check-in','Check-out','Gross hours','Late minutes','Early leave minutes','Status']); s.freeze_panes='D2'
  for d in range(1,calendar.monthrange(year,m)[1]+1):
   day=date(year,m,d)
   for e,n in names.items():
    i,o=rows.get((e,day.isoformat()),(None,None)); a=time.fromisoformat(i) if i else None; b=time.fromisoformat(o) if o else None; x=s.max_row+1
    s.append([day,e,n,a,b,f'=IF(COUNT(D{x}:E{x})=2,(E{x}-D{x})*24,"")',f'=IF(ISNUMBER(D{x}),MAX(0,(D{x}-TIME(9,0,0))*1440),"")',f'=IF(ISNUMBER(E{x}),MAX(0,(TIME(18,0,0)-E{x})*1440),"")','Complete' if o else 'Checked in' if i else ''])
  for col in 'ABCDEFGHI': s.column_dimensions[col].width=19
 buf=io.BytesIO(); w.save(buf); return Response(buf.getvalue(),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
