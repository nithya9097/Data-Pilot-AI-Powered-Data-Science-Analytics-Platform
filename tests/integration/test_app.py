import unittest
import json
from unittest.mock import patch
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.services.analysis import parse,export_csv,transform

class Tests(unittest.TestCase):
    def setUp(self):
        self.c=TestClient(app,headers={'X-DataPilot':'local'})
        self.sample=self.c.post('/load?sample=true').json()

    def run_job(self,job,**kw):
        response=self.c.post('/run/'+job,json=dict(key=self.sample['key'],**kw))
        self.assertEqual(response.status_code,200,response.text[:180])
        return response.json()

    def test_sample(self):
        self.assertEqual((self.sample['n'],self.sample['missing'],self.sample['dupes']),(1487,36,12))
        clean=self.run_job('profile',actions=['trim','dedup','median','mode'])
        self.assertEqual((clean['n'],clean['missing'],clean['dupes']),(1475,0,0))
        self.assertEqual(self.run_job('profile')['n'],1487)

    def test_query(self):
        r=self.run_job('ask',q='Sum Sales by Region',actions=['dedup'])
        self.assertAlmostEqual(r['value'],3573979.73)
        self.assertEqual(r['points'][0][0],'South')
        self.assertEqual(self.run_job('ask',q='count rows')['value'],1487)
        self.assertEqual(self.c.post('/run/ask',json={'key':self.sample['key'],'q':'sum Sales for West'}).status_code,400)

    def test_ollama_plan_with_mock(self):
        with patch('backend.app.services.questions.httpx.Client') as client:
            plan=dict(op='sum',metric='Sales',group='Region',order='desc')
            mock=client.return_value.__enter__.return_value.post.return_value
            mock.json.return_value={'message':{'content':json.dumps(plan)}}
            self.assertAlmostEqual(self.run_job('ask',q='Which region leads sales?',model='local')['value'],3600436.84)
            plan['metric']='Bad column'
            mock.json.return_value={'message':{'content':json.dumps(plan)}}
            self.assertEqual(self.c.post('/run/ask',json=dict(key=self.sample['key'],model='local',q='sales')).status_code,400)

    def test_empty_fields(self):
        df=parse(b'Code,Price,Other\n001,3,\n002,,\n003,1,\n')
        clean=transform(df,['trim','median','mode'])
        self.assertEqual(clean.iloc[0,0],'001')
        self.assertEqual(float(clean.iloc[1,1]),2.)
        self.assertTrue(clean.Other.isna().all())

    def test_formula_guard(self):
        output=export_csv(parse(b'code,amount\n=2+2,-1\n')).decode('utf-8-sig')
        self.assertIn("'=2+2,-1",output)

    def test_upload(self):
        for invalid in [b'',b'a,a\n1,2',b'x\n1,2',b'\xff']:
            self.assertEqual(self.c.post('/load',content=invalid).status_code,400)
        result=self.c.post('/load',content=b'Name,Sales\n"Hello, world",123\n').json()
        self.assertEqual(result['preview'],[['Hello, world','123']])

    def test_classification(self):
        cfg=dict(target='Returned',features=['Region','Category','Channel','Sales','Delivery days'])
        r=self.run_job('train',**cfg)
        self.assertEqual(r['test'],295)
        self.assertGreater(r['scores'][0][1],.65)
        self.assertEqual(r,self.run_job('train',**cfg,actions=['median','mode']))

    def test_regression(self):
        r=self.run_job('train',target='Profit',features=['Category','Sales'],task='regression')
        self.assertEqual(len(r['scores']),3)
        self.assertGreater(r['scores'][0][1],0)
        self.assertLessEqual(r['scores'][0][1],r['scores'][-1][1])

    def test_target_overlap(self):
        r=self.c.post('/run/train',json=dict(key=self.sample['key'],target='Sales',features=['Sales']))
        self.assertEqual(r.status_code,400)

if __name__=='__main__':
    unittest.main()
