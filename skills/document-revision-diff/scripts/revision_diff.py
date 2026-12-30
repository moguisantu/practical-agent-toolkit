"""Local text-content comparison, with locators. See SKILL.md for coverage."""
import argparse
from collections import defaultdict, deque
from difflib import SequenceMatcher
import json
from pathlib import Path
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
from zipfile import BadZipFile, ZipFile

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
MAXFILE = 20_000_000
MAXROWS = 12_000
MAXLEN = 4096
MAXPAIRS = 6000
HEAD = re.compile(r'^#{1,6}\s+(.+)$')
def normalized(s):
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFC', s)).strip()


def pdf_visual_review(page):
    """Find page-specific visual coverage hazards without decoding image pixels.

    Any XObject may contain an image, form, chart or other visual content.
    Conservatively mark even unused resources or a logo. Check inline image
    operators separately. This is not a visual-content or OCR detector.
    """
    try:
        resources = page.get('/Resources')
        if resources is not None:
            xobjects = resources.get_object().get('/XObject')
            if xobjects is not None and xobjects.get_object():
                return 'image/form XObject resources present; inspect visual content (only selectable text compared)'
        contents = page.get_contents()
        if contents is not None and any(op in (b'INLINE IMAGE', b'BI', b'ID', b'EI')
                                        for _, op in contents.operations):
            return 'inline image present; inspect visual content (only selectable text compared)'
    except Exception:
        return 'image/visual resource check failed; inspect page visually (only selectable text compared)'
    return None


def read_doc(path):
    path = Path(path)
    if path.stat().st_size > MAXFILE:
        raise ValueError('File exceeds 20 MB; split it into known sections first.')
    fmt = path.suffix.lower()
    if fmt not in ('.txt', '.md', '.docx', '.pdf'):
        raise ValueError('Unsupported type: use UTF-8 TXT/MD, DOCX, or text-layer PDF.')
    rows, warnings, holes = [], [], []
    section = ''
    def add(text, loc, heading=None):
        nonlocal section
        text = text.strip()
        if not text:
            return
        clean = normalized(text)
        marker = HEAD.fullmatch(clean)
        if heading or marker:
            section = normalized(heading or marker.group(1))
        if len(rows) >= MAXROWS or len(clean) > MAXLEN:
            raise ValueError('Comparison limit exceeded: split input (12,000 units; 4,096 characters/unit).')
        rows.append(dict(at=loc, section=section, text=text, norm=clean))
    if fmt in ('.txt', '.md'):
        for i, line in enumerate(path.read_text(encoding='utf-8-sig').splitlines(), 1):
            add(line, 'line '+str(i))
    elif fmt == '.pdf':
        try:
            from pypdf import PdfReader
        except ImportError as e:
            raise ValueError('PDF input needs pypdf. Install it locally or supply UTF-8 text.') from e
        warnings.append('Only extracted text is compared. Layout, images, handwritten content, and missing text on mixed pages are not verified. PDF line numbers are extraction order.')
        try:
            reader = PdfReader(path)
            if reader.is_encrypted:
                raise ValueError('Encrypted PDF unsupported; provide a readable copy.')
            if len(reader.pages) > 500:
                raise ValueError('PDF exceeds the 500-page limit.')
            for i, page in enumerate(reader.pages, 1):
                label = 'PDF p.'+str(i)
                try:
                    lines = (page.extract_text() or '').splitlines()
                except Exception:
                    holes.append(label+': text extraction failed')
                    continue
                if not any(x.strip() for x in lines):
                    holes.append(label+': no selectable text (blank or scan; no OCR performed)')
                    continue
                visual = pdf_visual_review(page)
                if visual:
                    holes.append(label+': '+visual)
                for j, line in enumerate(lines, 1):
                    add(line, label+' line '+str(j))
        except ValueError:
            raise
        except Exception as e:
            raise ValueError('Cannot read this PDF; verify it opens locally.') from e
    else:
        warnings.append('DOCX body paragraphs and simple table cells only. Physical pages, formatting, fields, headers/footers, footnotes, comments, text boxes, and media are not compared.')
        try:
            with ZipFile(path) as z:
                info = z.getinfo('word/document.xml')
                if info.file_size > MAXFILE:
                    raise ValueError('DOCX body exceeds 20 MB.')
                xml = z.read(info)
            if b'<!DOCTYPE' in xml.upper():
                raise ValueError('DTD is not supported.')
            dom = ET.fromstring(xml)
        except (ET.ParseError, BadZipFile, KeyError) as e:
            raise ValueError('Invalid DOCX: no readable Word document body.') from e
        if any(dom.find('.//'+W+t) is not None for t in ['ins','del','moveFrom','moveTo']):
            raise ValueError('DOCX contains tracked changes. Compare accepted/rejected copies with known revision state.')
        body = dom.find(W+'body')
        if body is None:
            raise ValueError('No DOCX body.')
        def para(p, loc, detect=True):
            tokens = []
            for child in p:
                if child.tag == W+'r':
                    runs=[child]
                elif child.tag == W+'hyperlink':
                    runs=child.findall(W+'r')
                elif child.tag in (W+'pPr', W+'bookmarkStart', W+'bookmarkEnd', W+'proofErr'):
                    continue
                else:
                    holes.append(loc+': unexamined inline element')
                    continue
                for r in runs:
                    for node in r:
                        if node.tag == W+'t':
                            tokens.append(node.text or '')
                        elif node.tag in (W+'tab', W+'br', W+'cr'):
                            tokens.append(' ')
                        elif node.tag != W+'rPr':
                            holes.append(loc+': unexamined inline/graphic element')
            s = ''.join(tokens)
            style = p.find(W+'pPr/'+W+'pStyle')
            st = style.get(W+'val','') if style is not None else ''
            add(s, loc, s if detect and re.match(r'^(heading|标题)\s*\d+$',st,re.I) else None)
        pi = ti = 0
        for item in body:
            if item.tag == W+'p':
                pi+=1; para(item,'body paragraph '+str(pi))
            elif item.tag == W+'tbl':
                ti+=1
                for ri,tr in enumerate(item.findall(W+'tr'),1):
                    for ci,tc in enumerate(tr.findall(W+'tc'),1):
                        cell=f'table {ti} row {ri} cell {ci}'
                        if any(c.tag not in {W+'p',W+'tcPr'} for c in tc):
                            holes.append(cell+': nested/non-paragraph contents not compared')
                        for j,p in enumerate(tc.findall(W+'p'),1):
                            para(p,cell+f' paragraph {j}', False)
            elif item.tag != W+'sectPr':
                holes.append('body: unsupported structure')
    if not rows:
        warnings.append('No nonblank comparison units; no conclusion about content equivalence.')
    return rows,dict(file=path.name, units=len(rows), limitations=warnings, unexamined=list(dict.fromkeys(holes)),
                     status='partial' if holes or not rows else 'extracted-text-only')

TOK=re.compile(r'[+−-]?\d+(?:[.:/年月,-]\d+)*(?:%|％|日|元|天|小时|人|页|分)?')
# Lexical prompts, not a conversion between number spellings and values.
# Restrict number words to common quantity units/classifiers to reduce noise.
QTY=re.compile(r'[零〇一二三四五六七八九十百千万亿两半壹贰叁肆伍陆柒捌玖拾佰仟]+\s*'
               r'(?:小时|分钟|份|张|项|件|个|名|位|人|页|本|套|次|条|年|月|日|天|元)'
               r'|\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|'
               r'eleven|twelve|dozen|half)\s+'
               r'(?:cop(?:y|ies)|originals?|forms?|documents?|pages?|items?|'
               r'people|persons?|participants?|days?|hours?|minutes?|weeks?|'
               r'months?|years?|dollars?|euros?|yuan)\b', re.I)
POL=re.compile(r'不得|不可|不再|无需|无须|禁止|允许|可以|必须|应当|仅限|至少|至多|不|未|无|\b(?:no|not|never|must|may|shall|required|optional|except|only|cannot)\b',re.I)
def cmp_docs(old,new):
    a,ca=read_doc(old); b,cb=read_doc(new)
    def key(row):
        # Never exact-match content across different table cells.
        return (row['section'], row['norm'],
                row['at'] if row['at'].startswith('table ') else '')
    def pub(x):
        return {k:v for k,v in x.items() if k!='norm'}
    bins=defaultdict(deque)
    for j,row in enumerate(b): bins[key(row)].append(j)
    matched={}; used=set(); changes=[]
    for i,row in enumerate(a):
        pool=bins[key(row)]
        if pool: matched[i]=j=pool.popleft(); used.add(j)
    maxj=-1; reordered=False
    for i,j in matched.items():
        if j<maxj:
            changes.append(dict(kind='order-review',before=pub(a[i]),after=pub(b[j]),
                                note='Unchanged text appears in a different relative order among matched records; inspect context.'))
            reordered=True
        else: maxj=j
    aa=[i for i in range(len(a)) if i not in matched]; bb=[j for j in range(len(b)) if j not in used]
    notes=[]
    left=set(aa); right=set(bb)
    if len(aa)*len(bb)<=MAXPAIRS:
        edges=defaultdict(list); rev=defaultdict(list)
        for i in aa:
            for j in bb:
                x,y=a[i],b[j]
                if x['section']!=y['section'] or (x['at'].startswith('table ') or y['at'].startswith('table ')) and x['at']!=y['at']: continue
                u,v=x['norm'],y['norm']
                if 2*min(len(u),len(v))/(len(u)+len(v))<.62: continue
                # Bound worst-case edit work; never truncate the reported excerpts.
                if len(u)*len(v)>200000: continue
                score=SequenceMatcher(None,u,v,autojunk=True).ratio()
                if score>=.62: edges[i].append((score,j)); rev[j].append((score,i))
        def best(pairs):
            pairs=sorted(pairs,reverse=True)
            return pairs[0][1] if pairs and (len(pairs)==1 or pairs[0][0]-pairs[1][0]>=.10) else None
        for i in aa:
            j=best(edges[i])
            if j is None or best(rev[j])!=i: continue
            left.remove(i);right.remove(j)
            x,y=a[i],b[j]
            changes.append(dict(kind='possible-edit',before=pub(x),after=pub(y),
                                number_or_date_changed=(TOK.findall(x['norm'])!=TOK.findall(y['norm'])
                                                        or QTY.findall(x['norm'])!=QTY.findall(y['norm'])),
                                obligation_or_negation_changed=POL.findall(x['norm'])!=POL.findall(y['norm'])))
    elif aa and bb:
        notes.append('Unmatched candidate matrix too large: skipped approximate pairing; inspect removed/added records.')
    for i in sorted(left): changes.append(dict(kind='removed-or-rewritten',before=pub(a[i])))
    for j in sorted(right): changes.append(dict(kind='added-or-rewritten',after=pub(b[j])))
    return dict(before=ca,after=cb,exact_pairs=len(matched),relative_order_review=reordered,notes=notes,changes=changes)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('before');p.add_argument('after');args=p.parse_args()
    try:
        out=cmp_docs(args.before,args.after)
    except (OSError,ValueError) as e:
        print('Cannot compare: '+str(e),file=sys.stderr);return 2
    sys.stdout.buffer.write((json.dumps(out,ensure_ascii=False,indent=2)+'\n').encode())
    return 0
if __name__=='__main__':sys.exit(main())
