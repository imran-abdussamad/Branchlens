import unittest
from unittest.mock import patch,MagicMock
from contracts import analyze
from gitlab import publish

class WidenTests(unittest.TestCase):
    def test_yaml_component_change(self):
        raw='''openapi: 3.0.0
paths:
  /users:
    post:
      requestBody:
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/User'
components:
  schemas:
    User:
      type: object
      properties:
        name: {type: string}
'''
        out=[]
        analyze({'openapi.yaml':raw},{'openapi.yaml':raw+'      required: [name]\n'},{'openapi.yaml'},lambda *x:out.append(x))
        self.assertTrue(any(x[0]=='API compatibility' and 'required property name' in x[3] for x in out))
    def test_deleted_migration(self):
        out=[]; old={'migrations/001.sql':'CREATE TABLE users (id int);','app.go':'query("users")'}
        analyze(old,{'app.go':'query("users")'},{'migrations/001.sql'},lambda *x:out.append(x))
        self.assertTrue(any(x[1]=='app.go' for x in out))
    @patch('gitlab.urlopen')
    def test_publish(self,open_url):
        open_url.return_value.__enter__.return_value.read.return_value=b'{"id":1}'
        self.assertEqual(publish('https://gitlab.example/api/v4',1,2,'secret',{'summary':'@user'}),{'id':1})
        req=open_url.call_args.args[0];self.assertEqual(req.full_url,'https://gitlab.example/api/v4/projects/1/merge_requests/2/notes');self.assertNotIn(b'@user',req.data)
