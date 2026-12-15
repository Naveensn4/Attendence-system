import os,tempfile,unittest,io
from unittest.mock import patch
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from cryptography.fernet import Fernet
import numpy as np
with tempfile.TemporaryDirectory() as d:
 os.environ.update(DATA_DIR=d,ADMIN_PASSWORD='test-admin-123',KIOSK_PASSWORD='test-kiosk-123',FACE_KEY=Fernet.generate_key().decode())
 import app
 class Tests(unittest.TestCase):
  def test_flow(self):
   c=TestClient(app.app); h={'X-Admin':'test-admin-123'}; k={'X-Kiosk':'test-kiosk-123'}
   self.assertEqual(c.get('/').status_code,200); self.assertEqual(c.get('/api/employees').status_code,401); self.assertEqual(len(c.get('/api/employees',headers=h).json()),5)
   v=np.ones(128,dtype='float32')/np.sqrt(128); v=v.astype('float32')
   with patch('app.vector',return_value=v):
    self.assertEqual(c.post('/api/enroll',headers=h,json={'employee_id':'1','consent':False,'image':'mock'}).status_code,400)
    self.assertEqual(c.post('/api/enroll',headers=h,json={'employee_id':'1','consent':True,'image':'mock'}).status_code,200)
    for action,status in [('in',200),('in',409),('out',200)]: self.assertEqual(c.post('/api/mark',headers=k,json={'action':action,'image':'mock'}).status_code,status)
   self.assertEqual(c.post('/api/manual',headers=h,json={'employee_id':'2','action':'in'}).status_code,200)
   r=c.get('/api/report/2026',headers=h); self.assertEqual(len(load_workbook(io.BytesIO(r.content)).sheetnames),12)
   self.assertEqual(c.delete('/api/templates/1',headers=h).status_code,200)
 unittest.main()
