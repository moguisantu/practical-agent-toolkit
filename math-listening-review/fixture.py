"""Illustrative only: silent PCM timing fixture with deliberately handwritten ASR-like strings."""
import json, wave
from pathlib import Path
CASES=[
('−8 的立方根','负八的立方根','富八的立方根'),
('分数 −3/4','负四分之三','负四分之三'),
('π 是圆周率','派是圆周率','派是元州率'),
('5! 读作五的阶乘','五的阶乘','五的阶程'),
('这是导数','这是导数','这是倒数'),
('这是倒数','这是倒数','这是倒数'),
('0.05 不等于 0.5','零点零五不等于零点五','零点五不等于零点五'),
('把箭头向左转','把箭头向左转','把箭头向左转'),
]
def create(p):
    p.mkdir(parents=True,exist_ok=True);n=len(CASES)
    with wave.open(str(p/'fixture.wav'),'wb') as w:w.setparams((1,2,8000,0,'NONE','not compressed'));w.writeframes(b'\0'*(2*8000*n))
    (p/'fixture.srt').write_text('\n\n'.join(f'{i+1}\n00:00:{i:02d},000 --> 00:00:{i+1:02d},000\n{v[0]}' for i,v in enumerate(CASES)),encoding='utf8')
    (p/'side.json').write_text(json.dumps([dict(id=str(i+1),spoken=v[1],asr=v[2]) for i,v in enumerate(CASES)],ensure_ascii=False),encoding='utf8')
if __name__=='__main__':
    import sys
    create(Path(sys.argv[1]))
