"""Mandarin math listening triage, not a speech or pronunciation score. Python >=3.10."""
from __future__ import annotations
import argparse, collections, hashlib, html, json, re, unicodedata, wave
from pathlib import Path
from dataclasses import dataclass
@dataclass(frozen=True)
class Cue:
    id: str; start: int; end: int; caption: str
TIM = r'(\d{2,}):([0-5]\d):([0-5]\d)[,.](\d{3})'
def milliseconds(t):
    h,m,s,ms=map(int,t); return ((h*60+m)*60+s)*1000+ms
def srt(text):
    out=[]; ids=set()
    for block in re.split(r'\n[ \t]*\n',text.lstrip('\ufeff').replace('\r\n','\n').strip()):
        lines=block.splitlines(); m=re.fullmatch(TIM+r'\s+-->\s+'+TIM,lines[1].strip()) if len(lines)>=3 else None
        if not m or not lines[0].strip().isdecimal(): raise ValueError('无效 SRT 段；需数字 ID、起止时间和字幕')
        a=milliseconds(m.groups()[:4]); b=milliseconds(m.groups()[4:]); k=lines[0].strip()
        if k in ids or a>=b or (out and a<out[-1].end): raise ValueError('重复 ID、逆序或重叠时间；仅支持单轨')
        ids.add(k); out.append(Cue(k,a,b,' '.join(x.strip() for x in lines[2:])))
    return out
D='零一二三四五六七八九'
def small(n):
    if not 0<=n<=9999: raise ValueError('限定 0–9999')
    if n==0:return D[0]
    out='';zero=False
    for div,u in [(1000,'千'),(100,'百'),(10,'十'),(1,'')]:
        d,n=divmod(n,div)
        if d:
            if zero:out+='零'
            if not (div==10 and d==1 and not out):out+=D[d]
            out+=u;zero=False
        elif out and n:zero=True
    return out
def number(x):
    left,dot,right=x.partition('.')
    if len(left)>4 or len(left)>1 and left.startswith('0'):return None
    return small(int(left))+('点'+''.join(D[int(c)] for c in right) if dot else '')
def flat(x):
    return ''.join(c for c in unicodedata.normalize('NFKC',x) if not c.isspace()).replace('−','-')
# Conservatively skip ambiguous contextual operators rather than invent a canonical reading.
PAT=re.compile(r'(?P<frac>-?[0-9]+/[0-9]+)|(?P<root>-?√[0-9]+)|(?P<factor>(?<![A-Za-z0-9])(?:[0-9]+|[a-z])!)|(?P<deg>-?[0-9]+(?:\.[0-9]+)?°)|(?P<dec>-?[0-9]+(?:\.[0-9]+)?)|(?P<cneg>负(?:根号)?[零一二两三四五六七八九十百千万点]+)|(?P<key>π|圆周率|导数|倒数|阶乘|奇点|分之|阶程|几点|根号)')
TERMS={'π':('圆周率','派','π'),'圆周率':('圆周率','π','派'),'导数':('导数',),'倒数':('倒数',),'阶乘':('阶乘',),'奇点':('奇点',),'根号':('根号',),'分之':('分之',)}
RISK={'导数':'导 dǎo，与倒数 dào shù 数学含义不同','倒数':'倒 dào，与导数 dǎo shù 数学含义不同','阶乘':'阶乘与「阶程」可同音；有字形分歧不代表发音错','奇点':'确认指的是复分析的奇点','π':'可读派或圆周率','圆周率':'π，可读派或圆周率'}
def scan(x):
    t=flat(x); out=[]
    for m in PAT.finditer(t):
        tok=m.group(); k=m.lastgroup; pre=t[:m.start()]; binary=tok.startswith('-') and bool(re.search(r'[A-Za-z0-9π)\]]$',pre))
        if k=='key' and tok not in TERMS:continue
        alt=[]; hint='对照音频，不只看转写'
        neg=tok.startswith('-'); raw=tok.lstrip('-'); prefix='负' if neg else ''
        if binary:hint='前面已有操作数，可能是减法/区间；不自动解释'
        elif k=='key':alt=list(TERMS[tok]);hint=RISK.get(tok,hint)
        elif k=='cneg':alt=[tok];hint='听清负号、根号和数值'
        elif k=='frac':
            a,b=raw.split('/');u=number(a);v=number(b)
            if u and v and int(b)!=0 and not (t[m.end():].startswith('/') or pre.endswith('/')):
                alt=[prefix+v+'分之'+u];hint='若是分数，先读分母，再读分子；日期或单位须依语境'
        elif k=='factor':
            n=raw[:-1]; s=number(n) if n.isascii() and n.isdigit() else n.lower()
            if s:alt=[s+'阶乘',s+'的阶乘'];hint='点乘或自然语言的叹号另判'
        elif k=='root':
            n=number(raw[1:])
            if n:alt=[prefix+'根号'+n];hint='检查根号前有没有负号'
        else:
            n=number(raw.rstrip('°')); tail='度' if k=='deg' else ''
            if n:alt=[prefix+n+tail];hint='留意符号、小数位或角度单位'
        out.append({'token':tok,'forms':alt,'hint':hint})
    return out
def compact_compare(v):
    # Preserve CJK and signs; NOT pinyin folding. Normalize only case/spacing/punctuation.
    raw=flat(v).lower()
    raw=re.sub(r"[0-9]+(?:\.[0-9]+)?",lambda m:number(m[0]) or m[0],raw)
    raw=raw.replace("°","度").replace("√","根号")
    raw=re.sub(r"(?<![0-9A-Za-z零一二两三四五六七八九十百千万π)\]])-","负",raw)
    # Preserve gaps between 2×60, 2,60, etc.; never create a fictitious 260.
    return "".join(c if c.isalnum() or c in "π!/-" else "|" for c in raw)
def take(hay,opts,used):
    nums="零一二两三四五六七八九十百千万点0123456789"
    for form in sorted({compact_compare(o) for o in opts},key=lambda z:(-len(z),z)):
        if not form:continue
        for m in re.finditer(re.escape(form),hay):
            l,r=m.span();span=set(range(l,r))
            if used & span:continue
            if (form[0] in nums and l and hay[l-1] in nums+"负-") or (form[-1] in nums and r<len(hay) and hay[r] in nums):continue
            used|=span;return True
    return False
def preview(cues,meta):
    ids={c.id for c in cues}
    if set(meta)-ids:raise ValueError("有未对应到字幕的 ID")
    rows=[]
    for c in cues:
        rec=meta.get(c.id,{});sp=rec.get("spoken","");asr=rec.get("asr")
        hits=scan(c.caption);heard=compact_compare(asr or "");expected=compact_compare(sp);used=set();used_ref=set()
        for h in sorted(hits,key=lambda z:-max([len(z["token"])]+list(map(len,z["forms"])))):
            opts=h["forms"];h["lexical"]="未对照"
            if not opts:continue
            forms=[*opts,h["token"]]
            if sp and not take(expected,forms,used_ref):
                h["lexical"]="字幕与口播稿表述不同";continue
            if asr is not None:
                h["lexical"]="有字面对应" if take(heard,forms,used) else "转写未见建议读法"
        priority='优先试听' if any(h['lexical']=='转写未见建议读法' for h in hits) else '建议抽听' if hits else '常规'
        rows.append(dict(id=c.id,start_ms=c.start,end_ms=c.end,caption=c.caption,spoken=sp,asr=asr,priority=priority,hits=hits))
    return rows
def side_input(obj):
    if isinstance(obj,dict) and 'samples' in obj:  # ttsproof write_reports output
        arr=[dict(id=r['id'],spoken=r.get('original_text',''),asr=r.get('asr_text') or None) for r in obj['samples']]
    elif isinstance(obj,list):arr=obj
    else:raise ValueError('sidecar 需数组或 ttsproof report.json.samples')
    result={}
    for r in arr:
        k=str(r['id'])
        if k in result or not isinstance(r.get('spoken',''),str) or r.get('asr') is not None and not isinstance(r['asr'],str):raise ValueError('sidecar 重复 ID 或文本类型错误')
        result[k]=r
    return result
def build(srtpath,wavpath,side,out):
    cues=srt(srtpath.read_text(encoding='utf-8-sig'))
    with wave.open(str(wavpath),'rb') as w:duration_ms=round(w.getnframes()*1000/w.getframerate())
    if cues[-1].end>duration_ms+1:raise ValueError('字幕超出 WAV 末尾')
    digest=hashlib.sha256()
    with wavpath.open('rb') as f:
        for block in iter(lambda:f.read(1<<20),b''):digest.update(block)
    rows=preview(cues,side_input(json.loads(side.read_text(encoding='utf-8-sig'))) if side else {})
    data=dict(schema=1,duration_ms=duration_ms,wav_size=wavpath.stat().st_size,wav_sha256=digest.hexdigest(),rows=rows)
    out.mkdir(parents=True,exist_ok=True); (out/'review.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    page=(Path(__file__).with_name('view.html')).read_text(encoding='utf-8')
    (out/'review.html').write_text(page.replace('@@DATA@@',json.dumps(data,ensure_ascii=False).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')),encoding='utf-8')
    return data
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('srt',type=Path);p.add_argument('wav',type=Path);p.add_argument('out',type=Path);p.add_argument('--side',type=Path,help='逐条 ID 对齐的文本数组或 ttsproof report.json')
    a=p.parse_args()
    try:
        r=build(a.srt,a.wav,a.side,a.out);print(json.dumps(dict(collections.Counter(row['priority'] for row in r['rows'])),ensure_ascii=False))
    except (OSError,ValueError,KeyError,TypeError,wave.Error) as e:p.exit(2,f'输入失败：{e}\n')
