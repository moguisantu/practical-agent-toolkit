import csv, io, json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import reconcile as rc


class Reconcile(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.r=Path(self.tmp.name)/"receipts.csv"; self.s=Path(self.tmp.name)/"statement.csv"

    def row(self, id="A", **kw):
        return dict(dict(id=id,date="2025-01-02",merchant="Demo Cafe",currency="USD",amount="15.00"),**kw)

    def write(self,path,rows,bom=False):
        fields = list(dict.fromkeys(k for row in rows for k in row)) or sorted(rc.BASE)
        with path.open("w",newline="",encoding="utf-8-sig" if bom else "utf-8") as f:
            w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)

    def case(self,rs,ss,days=3):
        self.write(self.r,rs);self.write(self.s,ss)
        return rc.analyze(rc.read_csv(self.r,True),rc.read_csv(self.s,False),days)

    def cli(self,*args,files=None,env=None):
        return subprocess.run([sys.executable,str(ROOT/"scripts/reconcile.py"),*(files or (self.r,self.s)),*args],
                              text=True,capture_output=True,encoding="utf-8",env=env)

    def test_documented_example(self):
        files=[ROOT/"examples/receipts.csv",ROOT/"examples/statement.csv"]
        before=[f.read_bytes() for f in files]; run=self.cli(files=files)
        self.assertEqual(run.returncode,0,run.stderr);o=json.loads(run.stdout)
        self.assertEqual([r["status"] for r in o["receipts"]],["ambiguous","ambiguous","unique_candidate","unique_candidate","unmatched"])
        self.assertEqual(o["receipts"][-1]["arithmetic"]["printed_minus_expected"],"1.00")
        self.assertEqual(o["totals_by_currency"],{"receipts":{"USD":"42.00","EUR":"24.00"},"statement":{"USD":"7.50","EUR":"24.00","CAD":"22.00"}})
        self.assertEqual(o["same_day_same_merchant_same_amount"]["receipts"],[["R1","R2"]])
        self.assertEqual(before,[f.read_bytes() for f in files])

    def test_both_degrees_not_first_candidate(self):
        a=self.row;o=self.case([a("R1",ref="A"),a("R2")],[a("S1",ref="A"),a("S2",ref="B")])
        self.assertEqual(o["receipts"][0]["candidates"],["S1"])
        self.assertTrue(all(r["status"]=="ambiguous" for k in ("receipts","statement") for r in o[k]))

    def test_signed_refunds_no_rounding(self):
        a=self.row;o=self.case([a(amount="-12.150",currency="KWD")],[a("positive",amount="12.15",currency="KWD"),
          a("match",amount="-12.15",currency="KWD"),a("fx",amount="-12.15"),a("different",amount="-12.151",currency="KWD")])
        self.assertEqual(o["receipts"][0]["candidates"],["match"])

    def test_inclusive_window_both_directions(self):
        a=self.row;o=self.case([a(date="2024-12-31")],[a("in",date="2025-01-03"),a("out",date="2025-01-04")])
        self.assertEqual(o["receipts"][0]["candidates"],["in"])
        self.assertEqual(self.case([a(date="2025-01-03")],[a(date="2024-12-31")],2)["receipts"][0]["status"],"unmatched")

    def test_shared_refs_and_mismatch_veto(self):
        a=self.row;o=self.case([a(ref="A001")],[a("resolved",merchant="Sub Processor",ref="A001"),
                    a("conflict",ref="a001"),a("amount_only",merchant="Other")])
        self.assertEqual(o["receipts"][0]["candidates"],["resolved"])

    def test_merchant_not_substring(self):
        o=self.case([self.row()],[self.row(merchant="Demo Cafe Another Shop")],31)
        self.assertEqual(o["receipts"][0]["status"],"unmatched")

    def test_arithmetic_matrix(self):
        x=dict(subtotal="10",tax="2",tip="3",discount="1")
        self.assertEqual(rc.parts_check(dict(x,basis="gross"),rc.money("12.000"))["status"],"matches_total")
        self.assertEqual(rc.parts_check(dict(x,basis="net"),rc.money("-14"))["status"],"matches_total")
        self.assertEqual(rc.parts_check(dict(x,basis="net"),rc.money("13.97"))["printed_minus_expected"],"-0.03")
        for z in (dict(x,basis=""),dict(x,basis="net",tax=""),dict(x,basis="gross",tip="")):
            self.assertEqual(rc.parts_check(z,rc.money("14"))["status"],"not_checked")
        with self.assertRaises(ValueError): rc.parts_check(dict(x,tip="-1"),rc.money("14"))

    def test_bom_unicode_and_citation(self):
        self.write(self.r,[self.row(merchant="ＣＡＦＥ,  ＬＴＤ",source="小票第2页")],True)
        self.write(self.s,[self.row(merchant="cafe / ltd")])
        env=dict(os.environ,PYTHONIOENCODING="cp1252")
        run=self.cli(env=env); self.assertEqual(run.returncode,0,run.stderr)
        o=json.loads(run.stdout)["receipts"][0]
        self.assertEqual((o["status"],o["row"],o["source"]),("unique_candidate","receipts.csv:2","小票第2页"))
        self.assertIn("小票第2页",self.cli("--format","csv",env=env).stdout)

    def test_bad_inputs_no_partial_report(self):
        a=self.row;self.write(self.s,[])
        for rs in ([a(),a()],[a(amount="NaN")],[a(amount="1e2")],[a(amount="1,000.0")],
                   [a(date="2025-02-29")],[a(date="2025-1-2")],[a(currency="usd")],
                   [a(id="")],[a(amount="1.1234567")],[a(tip="n/a")],[a(basis="maybe")]):
            with self.subTest(rs=rs):
                self.write(self.r,rs);p=self.cli()
                self.assertEqual((p.returncode,p.stdout),(2,""));self.assertIn("receipts.csv:",p.stderr)

    def test_invalid_columns_and_csv(self):
        self.write(self.s,[])
        for bad in ("id,date\n","id,date,merchant,currency,amount,id\n",
         "id,date,merchant,currency,amount\nR,2025-01-01,Demo,USD,1,extra\n",
         "id,date,merchant,currency,amount\nR,2025-01-01,Demo,USD\n",
         'id,date,merchant,currency,amount\nR,2025-01-01,"unclosed'):
            self.r.write_text(bad,encoding="utf-8"); self.assertEqual(self.cli().returncode,2)

    def test_empty_scope_or_file_error(self):
        self.write(self.r,[]);self.write(self.s,[])
        self.assertEqual(json.loads(self.cli().stdout)["receipts"],[])
        self.assertEqual(self.cli("--days","32").returncode,2)
        self.assertEqual(self.cli(files=[self.r,self.r]).returncode,2)

    def test_size_caps_no_silent_truncation(self):
        a=self.row
        with mock.patch.object(rc,"MAX_ROWS",1):
            with self.assertRaisesRegex(ValueError,"more than"): self.case([a("1"),a("2")],[])
        with mock.patch.object(rc,"MAX_EDGES",2):
            with self.assertRaisesRegex(ValueError,"too many"): self.case([a("1"),a("2")],[a("x"),a("y")])

    def test_spreadsheet_formula_guard(self):
        a=self.row;self.write(self.r,[a(id="@row",merchant="=5+7",amount="-1.25",source="+P")]);self.write(self.s,[])
        r=self.cli("--format","csv");self.assertEqual(r.returncode,0,r.stderr)
        item=next(csv.DictReader(io.StringIO(r.stdout)))
        self.assertEqual((item["id"],item["merchant"],item["source"],item["amount"]),("TEXT: @row","TEXT: =5+7","TEXT: +P","-1.25"))
        self.assertEqual(json.loads(self.cli().stdout)["receipts"][0]["merchant"],"=5+7")

    def test_full_width_formula_like_values(self):
        self.write(self.r,[self.row(id="＝1+1",merchant="＠SUM",source="＋1")])
        self.write(self.s,[self.row(id="－2",merchant="Example",source="normal")])
        out=self.cli("--format","csv")
        self.assertEqual(out.returncode,0,out.stderr)
        rows=list(csv.DictReader(io.StringIO(out.stdout,newline="")))
        self.assertEqual((rows[0]["id"],rows[0]["merchant"],rows[0]["source"],rows[1]["id"]),
                         ("TEXT: ＝1+1","TEXT: ＠SUM","TEXT: ＋1","TEXT: －2"))
        self.assertEqual(json.loads(self.cli().stdout)["receipts"][0]["id"],"＝1+1")

    def test_obscured_prefix_and_leading_controls(self):
        for s in ("  =2+3","\t=2+3","\r@SUM","\n-2","\u200b＝1","\ufeff+3","\x01-4","'=2","\u3000＠A"):
            with self.subTest(s=s):
                self.assertTrue(rc.safe_cell(s).startswith("TEXT: "))
        self.write(self.r,[self.row(id="\u200b＝2",merchant="\ufeff+3",source="\x01-4")])
        self.write(self.s,[])
        out=self.cli("--format","csv")
        self.assertEqual(out.returncode,0,out.stderr)
        row=next(csv.DictReader(io.StringIO(out.stdout,newline="")))
        self.assertEqual((row["id"],row["merchant"],row["source"]),
                         ("TEXT: \\u200b＝2","TEXT: \\ufeff+3","TEXT: \\u0001-4"))
        self.assertEqual(json.loads(self.cli().stdout)["receipts"][0]["source"],"\x01-4")

    def test_literal_cr_lf_and_field_separators_no_extra_records(self):
        hostile="receipt,; \"quote\"\r=1+1\n+2"
        self.write(self.r,[self.row(source=hostile,merchant="Merchant\r=2"),self.row(id="B",source="source\r=4")])
        self.write(self.s,[])
        inputs=(self.r.read_bytes(),self.s.read_bytes())
        self.assertIn(b"source\r=4",inputs[0])
        out=self.cli("--format","csv")
        self.assertEqual(out.returncode,0,out.stderr)
        rows=list(csv.DictReader(io.StringIO(out.stdout,newline="")))
        self.assertEqual(len(rows),2)
        self.assertTrue(all(r["side"]=="receipts" for r in rows))
        self.assertEqual(rows[0]["source"],"receipt,; \"quote\"\\u000d=1+1\\u000a+2")
        self.assertEqual(rows[0]["merchant"],"Merchant\\u000d=2")
        self.assertEqual(rows[1]["source"],"source\\u000d=4")
        self.assertEqual(out.stdout.count("\n"),3)
        self.assertEqual(json.loads(self.cli().stdout)["receipts"][0]["source"],hostile)
        self.assertEqual(inputs,(self.r.read_bytes(),self.s.read_bytes()))

if __name__=="__main__": unittest.main()
