import json, tempfile, unittest
from pathlib import Path
from review import *
from fixture import create
def row(cap,asr):return preview([Cue('1',0,1,cap)],{'1':{'asr':asr}})[0]
class Cases(unittest.TestCase):
 def test_numbers(self):
    for n,s in [(0,'零'),(10,'十'),(1001,'一千零一'),(1010,'一千零一十'),(9999,'九千九百九十九')]:self.assertEqual(small(n),s)
 def test_negative(self):self.assertEqual(row('−8','八')['priority'],'优先试听')
 def test_cneg(self):self.assertEqual(row('负八','富八')['priority'],'优先试听')
 def test_decimal(self):self.assertEqual(row('0.05','零点五')['priority'],'优先试听')
 def test_numbers_not_substrings(self):self.assertEqual(row('8','八十')['priority'],'优先试听')
 def test_fraction(self):
    self.assertEqual(row('−3/4','负四分之三')['priority'],'建议抽听');self.assertEqual(row('3/4','三分之四')['priority'],'优先试听')
 def test_fraction_undef(self):self.assertEqual(scan('3/0')[0]['forms'],[])
 def test_binary(self):self.assertEqual(scan('3−4')[1]['forms'],[])
 def test_degree(self):self.assertEqual(scan('−60°')[0]['forms'],['负六十度'])
 def test_asr_formatted_degree(self):self.assertEqual(row('180°','180度')['priority'],'建议抽听')
 def test_math_separator_not_joined(self):self.assertEqual(row('2、60°','2×60度')['priority'],'建议抽听')
 def test_caption_not_verbatim_speech(self):
    r=preview([Cue('1',0,3,'半径为 2，答案是 2')],{'1':{'spoken':'答案是二','asr':'答案是二'}})[0];self.assertEqual(r['priority'],'建议抽听');self.assertIn('字幕与口播稿表述不同',[h['lexical'] for h in r['hits']])
 def test_root(self):self.assertEqual(scan('−√3')[0]['forms'],['负根号三'])
 def test_factor(self):self.assertEqual(row('5!','五的阶乘')['priority'],'建议抽听')
 def test_pi(self):self.assertEqual(row('π','派')['priority'],'建议抽听')
 def test_math_words(self):
    for e,a in [('导数','倒数'),('倒数','导数'),('阶乘','阶程')]:self.assertEqual(row(e,a)['priority'],'优先试听')
 def test_repetition(self):self.assertEqual(row('−8 再减 −8','负八')['priority'],'优先试听')
 def test_no_autopass(self):self.assertNotIn('pass',str(row('导数','导数')));self.assertEqual(row('导数','导数')['priority'],'建议抽听')
 def test_srt(self):
    self.assertEqual(srt('\ufeff1\r\n01:02:03,004 --> 01:02:04,005\r\n一\r\n二')[0],Cue('1',3723004,3724005,'一 二'))
 def test_invalid_srt(self):
    for s in ['','1\n00:00:02,000 --> 00:00:01,999\noops','1\n00:00:00,000 --> 00:00:02,000\na\n\n2\n00:00:01,000 --> 00:00:03,000\nb']:self.assertRaises(ValueError,srt,s)
 def test_upstream_shape(self):self.assertEqual(side_input({'samples':[{'id':'1','original_text':'导数','asr_text':'倒数','verdict':'pass'}]})['1']['asr'],'倒数')
 def test_duplicate_or_unknown_id(self):
    self.assertRaises(ValueError,side_input,[{'id':'a'},{'id':'a'}]);self.assertRaises(ValueError,preview,[],{'1':{}})
 def test_real_entry(self):
    import subprocess,sys
    with tempfile.TemporaryDirectory() as td:
      t=Path(td);create(t);r=subprocess.run([sys.executable,str(Path(__file__).with_name('review.py')),str(t/'fixture.srt'),str(t/'fixture.wav'),str(t/'out'),'--side',str(t/'side.json')],check=True,capture_output=True)
      j=json.loads((t/'out/review.json').read_text());self.assertEqual(len(j['rows']),8);self.assertEqual(j['duration_ms'],8000);self.assertTrue((t/'out/review.html').is_file())
 def test_markup_and_oob(self):
    with tempfile.TemporaryDirectory() as td:
      t=Path(td);create(t);f=t/'fixture.srt';f.write_text('1\n00:00:00,000 --> 00:00:01,000\n</script><b>');build(f,t/'fixture.wav',None,t/'out');self.assertNotIn('</script><b>',(t/'out/review.html').read_text())
      f.write_text('1\n00:00:00,000 --> 00:02:01,000\n音');self.assertRaises(ValueError,build,f,t/'fixture.wav',None,t/'o')
if __name__=='__main__':unittest.main()
