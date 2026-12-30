import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile
from xml.sax.saxutils import escape

P=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('revision_diff', P/'scripts/revision_diff.py')
mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
NS='http://schemas.openxmlformats.org/wordprocessingml/2006/main'
class Tests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.d=Path(t.name)
    def txt(self,n,s):
        f=self.d/n;f.write_text(s,encoding='utf-8');return f
    def comp(self,a,b):return mod.cmp_docs(self.txt('a.txt',a),self.txt('b.txt',b))
    def word(self,name,body):
        f=self.d/name
        with ZipFile(f,'w') as z:z.writestr('word/document.xml',f'<w:document xmlns:w="{NS}"><w:body>'+body+'</w:body></w:document>')
        return f
    def test_examples(self):
        r=mod.cmp_docs(P/'assets/before.txt',P/'assets/after.txt')
        self.assertEqual([i['kind'] for i in r['changes']],['possible-edit']*3)
        self.assertTrue(r['changes'][0]['number_or_date_changed'])
        self.assertTrue(r['changes'][1]['obligation_or_negation_changed'])
        self.assertTrue(r['changes'][2]['number_or_date_changed'])
        self.assertEqual(r['changes'][0]['before']['at'],'line 2')
    def test_reorder(self):
        r=self.comp('one\ntwo\nthree','three\none\ntwo')
        self.assertTrue(r['relative_order_review']);self.assertTrue(all(v['kind']=='order-review' for v in r['changes']))
    def test_prefix(self):
        self.assertFalse(self.comp('ONE\nTWO','hello\nONE\nTWO')['relative_order_review'])
    def test_repeat(self):
        ch=self.comp('A\nA\nA','A\nA')['changes'];self.assertEqual(len(ch),1);self.assertEqual(ch[0]['kind'],'removed-or-rewritten')
    def test_scope(self):
        ch=self.comp('# X\nFee 60\n# Y','# X\n# Y\nFee 60')['changes']
        self.assertEqual(sorted(x['kind'] for x in ch),['added-or-rewritten','removed-or-rewritten'])
    def test_space_case(self):
        self.assertFalse(self.comp('Price:    5','Price: 5')['changes']);self.assertTrue(self.comp('ABCD','Abcd')['changes'])
    def test_date_and_negation_chinese(self):
        r=self.comp('准入日期为 2026-11-03，不得代领。','准入日期为 2026-11-30，允许代领。')['changes'][0]
        self.assertTrue(r['number_or_date_changed'] and r['obligation_or_negation_changed'])
    def test_row_locators(self):
        def p(s):return '<w:p><w:r><w:t>'+escape(s)+'</w:t></w:r></w:p>'
        def tbl(s):return '<w:tbl><w:tr><w:tc>'+p(s)+'</w:tc></w:tr></w:tbl>'
        raw=mod.cmp_docs(self.word('a.docx',p('Hi')+tbl('Fee: 14')),self.word('b.docx',p('Hi')+tbl('Fee: 15')))
        self.assertEqual(raw['changes'][0]['after']['at'],'table 1 row 1 cell 1 paragraph 1')
    def test_tracked(self):
        with self.assertRaisesRegex(ValueError,'tracked changes'):mod.read_doc(self.word('a.docx','<w:p><w:ins/></w:p>'))
    def test_invalid_document(self):
        with self.assertRaisesRegex(ValueError,'Invalid DOCX'):mod.read_doc(self.txt('a.docx','not a zip'))
    def test_unsupported_and_cli(self):
        r=subprocess.run([sys.executable,str(P/'scripts/revision_diff.py'),str(self.txt('a.xlsx','n')),str(self.txt('b.txt','N'))],capture_output=True)
        self.assertEqual(r.returncode,2);self.assertIn(b'Unsupported',r.stderr)
    def test_blank(self):
        r=self.comp('','');self.assertEqual(r['before']['status'],'partial');self.assertTrue(r['before']['limitations'])
    def test_pdf(self):
        try:
            from pypdf import PdfWriter
            from pypdf.generic import DictionaryObject,NameObject,DecodedStreamObject
        except ImportError:self.skipTest('pypdf optional')
        def pdf(n,day):
            w=PdfWriter();p=w.add_blank_page(width=256,height=256)
            font=DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica')})
            p[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):font})})
            s=DecodedStreamObject();s.set_data(f'BT /F1 12 Tf 10 50 Td (Deadline May {day}) Tj ET'.encode())
            p[NameObject('/Contents')]=w._add_object(s);w.add_blank_page(width=256,height=256)
            f=self.d/n;w.write(f);return f
        r=mod.cmp_docs(pdf('a.pdf',10),pdf('b.pdf',12))
        self.assertTrue(r['changes'][0]['number_or_date_changed']);self.assertTrue(r['changes'][0]['before']['at'].startswith('PDF p.1'))
        self.assertEqual(r['before']['status'],'partial');self.assertIn('PDF p.2',r['before']['unexamined'][0])
    def test_quantity_words(self):
        for before,after in [
            ('提交报名表一份。','提交报名表两份。'),
            ('至少提交材料三十份。','至少提交材料三十一份。'),
            ('Submit one copy of the registration form.','Submit two copies of the registration form.'),
        ]:
            r=self.comp(before,after)['changes'][0]
            self.assertEqual(r['kind'],'possible-edit')
            self.assertTrue(r['number_or_date_changed'])
        r=self.comp('在通知中列出一份报名表。','在公告中列出一份报名表。')['changes'][0]
        self.assertFalse(r['number_or_date_changed'])
    def test_mixed_pdf_pages(self):
        # Identical selectable title, different image-only body. Cover external
        # image, nested form, inline image. No Pillow, renderer, OCR or network.
        try:
            from pypdf import PdfWriter
            from pypdf.generic import DictionaryObject, NameObject, NumberObject, ArrayObject, DecodedStreamObject
        except ImportError:
            self.skipTest('pypdf optional')
        def make_pdf(name,color,mode):
            w=PdfWriter();page=w.add_blank_page(width=300,height=300)
            N=NameObject
            font=DictionaryObject({N('/Type'):N('/Font'),N('/Subtype'):N('/Type1'),N('/BaseFont'):N('/Helvetica')})
            resources=DictionaryObject({N('/Font'):DictionaryObject({N('/F1'):font})})
            raw=bytes([color,20,30])
            ops=b'BT /F1 14 Tf 10 280 Td (Annex A) Tj ET q 200 0 0 90 10 100 cm '
            if mode=='inline':
                ops+=b'BI /W 1 /H 1 /BPC 8 /CS /RGB ID '+raw+b' EI Q'
            else:
                image=DecodedStreamObject();image.set_data(raw)
                image.update({N('/Type'):N('/XObject'),N('/Subtype'):N('/Image'),N('/Width'):NumberObject(1),
                              N('/Height'):NumberObject(1),N('/BitsPerComponent'):NumberObject(8),N('/ColorSpace'):N('/DeviceRGB')})
                image_ref=w._add_object(image)
                if mode=='form':
                    form=DecodedStreamObject();form.set_data(b'/I0 Do')
                    form.update({N('/Type'):N('/XObject'),N('/Subtype'):N('/Form'),N('/BBox'):ArrayObject([NumberObject(v) for v in (0,0,1,1)]),
                                 N('/Resources'):DictionaryObject({N('/XObject'):DictionaryObject({N('/I0'):image_ref})})})
                    image_ref=w._add_object(form)
                resources[N('/XObject')]=DictionaryObject({N('/X0'):image_ref})
                ops+=b'/X0 Do Q'
            page[N('/Resources')]=resources
            contents=DecodedStreamObject();contents.set_data(ops)
            page[N('/Contents')]=w._add_object(contents)
            f=self.d/name;w.write(f);return f
        for mode in ('image','form','inline'):
            with self.subTest(mode=mode):
                r=mod.cmp_docs(make_pdf('a-'+mode+'.pdf',10,mode),make_pdf('b-'+mode+'.pdf',50,mode))
                self.assertEqual(r['exact_pairs'],1)
                self.assertEqual(r['changes'],[])
                for side in ('before','after'):
                    self.assertEqual(r[side]['status'],'partial')
                    self.assertTrue(any(x.startswith('PDF p.1:') and 'inspect visual content' in x
                                        for x in r[side]['unexamined']))
    def test_pdf_visual_check_errors(self):
        class Broken:
            def get(self,key):
                raise ValueError('bad resource')
        self.assertIn('check failed',mod.pdf_visual_review(Broken()))
    def test_cli_example(self):
        import json
        r=subprocess.run([sys.executable,str(P/'scripts/revision_diff.py'),str(P/'assets/before.txt'),str(P/'assets/after.txt')],capture_output=True,check=True)
        self.assertEqual(len(json.loads(r.stdout)['changes']),3)
if __name__=='__main__':unittest.main()
