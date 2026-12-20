from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local_fastapi import server


class Recovery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.enterContext(patch.multiple(server, DATA=root, DB_PATH=root/'test.db', FILES=root/'files'))
        self.admin = self.enterContext(TestClient(server.app))
        self.student = TestClient(server.app)
        self.guest = TestClient(server.app)
        self.credentials = dict(firstName='Имя', lastName='Фамилия', middleName='Отчество', password='MySecret_12345')
        for client, first in ((self.admin,'Админ'),(self.student,'Имя')):
            self.assertEqual(self.post(client,dict(self.credentials,action='register',firstName=first)).status_code,200)
        self.uid = self.student.get('/api/account/me').json()['user']['id']
        self.issue = dict(action='issueCode',userId=self.uid,password=self.credentials['password'])

    def post(self, client, data):
        return client.post('/api/account',json=data)

    def code(self):
        return self.post(self.admin,self.issue).json()['code']

    def reset(self, code):
        return self.post(self.guest,dict(action='resetPassword',code=code,password='New-Password-123'))

    def test_reset(self):
        old, code = self.code(), self.code()
        self.assertEqual(self.reset(old).status_code,400)
        self.assertEqual(self.reset(code).status_code,200)
        self.assertIsNone(self.student.get('/api/account/me').json()['user'])
        self.assertEqual(self.reset(code).status_code,400)
        self.assertEqual(self.post(self.guest,dict(self.credentials,action='login')).status_code,401)
        self.assertEqual(self.post(self.guest,dict(self.credentials,action='login',password='New-Password-123')).status_code,200)

    def test_access(self):
        self.assertEqual(self.post(self.guest,self.issue).status_code,401)
        self.assertEqual(self.post(self.student,self.issue).status_code,403)
        self.assertEqual(self.post(self.student,dict(action='recoveryStudents')).status_code,403)
        self.assertEqual(self.post(self.admin,dict(self.issue,password='Incorrect1234')).status_code,400)
        aid = self.admin.get('/api/account/me').json()['user']['id']
        self.assertEqual(self.post(self.admin,dict(self.issue,userId=aid)).status_code,400)
        self.assertEqual(self.post(self.admin,dict(action='recoveryStudents')).json()['students'][0]['id'],self.uid)
        code = self.code()
        with server.database() as db:
            db.execute("UPDATE recovery_codes SET expires_at='2000-01-01'")
        self.assertEqual(self.reset(code).status_code,400)
        for _ in range(9):
            self.assertEqual(self.reset('wrong').status_code,400)
        self.assertEqual(self.reset(code).status_code,429)

