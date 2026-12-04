import unittest
from go_support import parse
from contracts import analyze

class GoSupportTests(unittest.TestCase):
    def test_exported_declarations_imports_and_routes(self):
        facts=parse('''package api
import (
"net/http"
"example.com/app/store"
)
type Invoice struct { ID string }
func CreateInvoice(ctx context.Context, id string) error { return nil }
func routes() { http.HandleFunc("/invoices", handler) }
''')
        self.assertIn('Invoice',facts['definitions'])
        self.assertIn('CreateInvoice',facts['definitions'])
        self.assertEqual(facts['required']['CreateInvoice'],2)
        self.assertTrue(any(x[2]=='example.com/app/store' for x in facts['imports']))
        self.assertTrue(any(x[1]=='/invoices' for x in facts['routes']))

class ContractTests(unittest.TestCase):
    def test_openapi_removal_and_addition(self):
        old={'openapi.yaml':'openapi: 3.0.0\npaths:\n  /users:\n    get:\n    post:\n'}
        new={'openapi.yaml':'openapi: 3.0.0\npaths:\n  /users:\n    get:\n  /orders:\n    post:\n'}
        findings=[]
        analyze(old,new,{'openapi.yaml'},lambda *args: findings.append(args))
        messages=[x[3] for x in findings]
        self.assertTrue(any('POST /users was removed' in m for m in messages))
        self.assertTrue(any('POST /orders was added' in m for m in messages))

    def test_destructive_migration_and_code_reference(self):
        old={'migrations/001.sql':'CREATE TABLE invoices (id int);','billing.py':'query("invoices")'}
        new={'migrations/001.sql':'DROP TABLE invoices;','billing.py':'query("invoices")'}
        findings=[]
        analyze(old,new,{'migrations/001.sql'},lambda *args: findings.append(args))
        self.assertTrue(any('Destructive SQL' in x[3] for x in findings))
        self.assertTrue(any(x[1]=='billing.py' and 'invoices' in x[3] for x in findings))

if __name__=='__main__': unittest.main()
