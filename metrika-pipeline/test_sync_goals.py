import unittest
from datetime import date
import sync_goals as g

class GoalCollectorTests(unittest.TestCase):
    def test_months(self):
        m=list(g.months(date(2026,3,3)))
        self.assertEqual(m,[(date(2026,1,1),date(2026,1,31)),(date(2026,2,1),date(2026,2,28)),(date(2026,3,1),date(2026,3,3))])
    def test_status(self):
        self.assertEqual(g.row_status("2026-12-05","2026-12-04",[]),"PRELIMINARY")
        self.assertEqual(g.row_status("2026-12-04","2026-12-04",[]),"OK")
        self.assertEqual(g.row_status("2026-12-04","2026-12-04",["sampled"]),"LIMITED")
    def test_sanitize(self):
        self.assertEqual(g.clean("/catalog/x?token=secret","ym:s:startURLPath"),"/catalog/x")
        self.assertEqual(g.clean("x@example.com","ym:s:UTMSource"),"(redacted)")
        self.assertEqual(g.clean("yandex","ym:s:UTMSource"),"yandex")
    def test_batch_offsets(self):
        rows=[["x"*100] for _ in range(10)]
        b=list(g.blocks("test",rows,max_bytes=400))
        self.assertEqual(sum(len(x["values"]) for x in b),10)
        self.assertEqual(b[0]["range"],"'test'!A1")
        self.assertEqual(b[1]["range"],"'test'!A"+str(len(b[0]["values"])+1))
    def test_goal_groups(self):
        self.assertEqual(list(g.chunks([1,2,3,4,5],4)),[[1,2,3,4],[5]])


    def test_recovery_splits_bad_batch(self):
        from unittest.mock import patch
        task=("ru","daily","2026-01-01","2026-12-06","all_goals",["1","2"])
        def fake(t,token,stamp,settled,visits_only=False):
            ids=t[5]
            ok=ids==["1"] or (ids==["2"] and visits_only)
            check=["ru","11882827","daily",t[2],t[3],t[4],",".join(ids),settled,"OK" if ok else "ERROR",1 if ok else 0,"" if ok else "API HTTP 400",stamp]
            return [ids] if ok else [],check
        with patch.object(g,"run_task",side_effect=fake):
            out=g.recover_task(task,"token","stamp","2026-12-05")
        self.assertEqual([x[1][6] for x in out],["1","2"])
        self.assertTrue(all(x[1][8]=="OK" for x in out))

    def test_unavailable_goal_remains_error(self):
        from unittest.mock import patch
        task=("ru","daily","2026-01-01","2026-12-06","all_goals",["1"])
        def fake(*args,**kwargs):
            return [],["ru","11882827","daily",task[2],task[3],task[4],"1","2026-12-05","ERROR",0,"API HTTP 400","stamp"]
        with patch.object(g,"run_task",side_effect=fake):
            out=g.recover_task(task,"token","stamp","2026-12-05")
        self.assertEqual(out[0][1][8],"ERROR")
        self.assertIn("visits-only",out[0][1][10])

if __name__=="__main__": unittest.main()
