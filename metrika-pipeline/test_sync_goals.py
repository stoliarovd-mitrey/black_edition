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

if __name__=="__main__": unittest.main()
