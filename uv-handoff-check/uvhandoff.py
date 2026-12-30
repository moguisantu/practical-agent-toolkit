"""Offline handoff checks for unpacked Keil MDK projects. No third-party imports."""
import argparse
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import stat
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict

VERSION = "0.1.1"
MAX_XML = 4 * 1024 * 1024
MAX_ITEMS = 100000
M = {
    "missing-file": "Referenced project file is absent.",
    "missing-directory": "Referenced include directory is absent.",
    "wrong-kind": "Reference resolves to the wrong type of entry.",
    "case-mismatch": "Spelling differs from the entry on disk; match its exact case.",
    "ambiguous-case": "Multiple entries differ only by case; ambiguous on Windows.",
    "machine-path": "Absolute, rooted or drive-relative path is not portable (path withheld).",
    "outside-root": "Reference leaves the supplied handoff directory (path withheld).",
    "dynamic-path": "Variable/pack token not expanded; verify in the intended MDK environment.",
    "unsupported-path": "Path is outside this tool's supported literal Windows syntax.",
    "link-skipped": "Link/reparse point not followed; provide a regular in-package entry.",
    "unreadable-dir": "Unable to inspect an in-package directory.",
    "missing-path-field": "A File entry has no FilePath.",
    "shared-output-dir": "Targets specify the same output directory; isolate intermediates.",
    "output-name-overlap": "Targets specify the same output directory and executable name.",
    "object-stem": "Distinct compile sources share a stem. MDK may index object names; check external scripts/maps.",
}
class Problem(ValueError):
    pass

def linklike(s):
    return stat.S_ISLNK(s.st_mode) or bool(getattr(s, "st_file_attributes", 0) & 0x400)

def bounded(text):
    if len(text) > 1000:
        raise Problem("path or target label exceeds input limit")
    return text

def q(s):
    return json.dumps(s, ensure_ascii=True)

def safe_entry(p, root):
    try:
        parts = p.relative_to(root).parts
    except ValueError:
        raise Problem("selected input outside --root")
    cursor = root
    for part in parts:
        cursor = cursor / part
        if linklike(cursor.lstat()):
            raise Problem("selected input passes through a link/reparse point")
    return p

def projects(entry, root):
    safe_entry(entry, root)
    st = entry.lstat()
    if stat.S_ISREG(st.st_mode) and entry.suffix.lower() == ".uvprojx":
        return [entry]
    if not stat.S_ISDIR(st.st_mode):
        raise Problem("supply a .uvprojx file or unpacked directory")
    found = []
    stack, count = [entry], 0
    while stack:
        d = stack.pop()
        with os.scandir(d) as ents:
            for e in ents:
                count += 1
                if count > MAX_ITEMS:
                    raise Problem("discovery inventory limit exceeded")
                typ = e.stat(follow_symlinks=False)
                if linklike(typ):
                    continue
                if stat.S_ISDIR(typ.st_mode) and e.name not in (".git", ".svn", "__pycache__"):
                    stack.append(Path(e.path))
                elif stat.S_ISREG(typ.st_mode) and e.name.lower().endswith(".uvprojx"):
                    found.append(Path(e.path))
                    if len(found) > 256:
                        raise Problem("over 256 projects; select a narrower input")
    if not found:
        raise Problem("no regular .uvprojx files found")
    return sorted(found, key=lambda p:p.as_posix())

def parse(path):
    with path.open("rb") as fp:
        buf = fp.read(MAX_XML+1)
    if len(buf)>MAX_XML:
        raise Problem("project XML exceeds 4 MiB")
    try:
        src = buf.decode("utf-8-sig")
    except UnicodeError:
        raise Problem("only UTF-8 project XML is supported")
    if "\0" in src or re.search(r"<!\s*(DOCTYPE|ENTITY)\b", src, re.I):
        raise Problem("DTD/entity declarations and NUL input are unsupported")
    try:
        doc = ET.fromstring(src)
    except ET.ParseError as e:
        raise Problem("invalid XML at line %d column %d" % e.position)
    nodes, count = [(doc,1)],0
    while nodes:
        el, depth = nodes.pop()
        count += 1
        if depth > 96 or count > 60000:
            raise Problem("XML structure exceeds limits")
        el.tag = el.tag.rsplit("}", 1)[-1]
        nodes.extend((ch,depth+1) for ch in el)
    if doc.tag!="Project" or not doc.findall("Targets/Target"):
        raise Problem("expected Project/Targets/Target")
    return doc

class Scan:
    def __init__(self,root):
        self.root, self.cache, self.findings = root, {}, []
        self.outputs = defaultdict(list)
        self.classes = defaultdict(int)
        self.cached_names = 0

    def report(self,code,ctx,ref="",detail=""):
        level = "error" if code in ("missing-file","missing-directory","wrong-kind","ambiguous-case","missing-path-field") else "warning"
        self.findings.append(dict(severity=level,code=code,project=ctx[0],target=ctx[1],field=ctx[2],reference=ref,detail=detail))

    def names(self,folder):
        if folder not in self.cache:
            names = defaultdict(list)
            with os.scandir(folder) as ls:
                for e in ls:
                    self.cached_names += 1
                    if self.cached_names > MAX_ITEMS:
                        raise Problem("reference metadata limit exceeded")
                    names[e.name.casefold()].append(e.name)
            self.cache[folder] = names
        return self.cache[folder]

    def resolve(self,raw,pr_dir,ctx,kind):
        raw = bounded(raw.strip().strip('"'))
        if not raw:
            return None
        w = PureWindowsPath(raw)
        if raw.startswith("::"):
            self.report("dynamic-path",ctx)
            return None
        if w.anchor or w.drive or raw.startswith("~"):
            self.report("machine-path",ctx)
            return None
        if any(s in raw for s in ("$", "%", "::")):
            self.report("dynamic-path",ctx)
            return None
        if re.search(r'[<>:"|?*\x00-\x1f]',raw) or any(
                p!=".." and (p.endswith((".", " ")) or re.fullmatch(r"(?i:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³])", p.split(".")[0].rstrip()) is not None)
                for p in w.parts):
            self.report("unsupported-path",ctx)
            return None
        # Check lexical scope without opening any metadata beyond the boundary.
        base = list(pr_dir.relative_to(self.root).parts)
        for p in w.parts:
            if p == "..":
                if not base:
                    self.report("outside-root",ctx)
                    return None
                base.pop()
            else:
                base.append(p)
        # Validate components as traversed; do not collapse link/../ or ghost/../.
        pos = pr_dir
        corrected = False
        for i,p in enumerate(w.parts):
            if p == "..":
                pos = pos.parent
                continue
            try:
                choices = self.names(pos).get(p.casefold(),[])
            except OSError:
                self.report("unreadable-dir",ctx,raw)
                return None
            if len(choices)>1:
                self.report("ambiguous-case",ctx,raw)
                return None
            if not choices:
                if kind == "output":
                    # Conceptual directories need not exist yet. Unobserved
                    # components cannot be discarded with ".." safely.
                    rest=w.parts[i:]
                    if ".." in rest:
                        self.report("unsupported-path",ctx,raw)
                        return None
                    if corrected:
                        self.report("case-mismatch",ctx,raw)
                    return pos.joinpath(*rest).relative_to(self.root).as_posix()
                self.report("missing-"+kind,ctx,raw)
                return None
            actual = choices[0]
            corrected |= p != actual
            pos = pos / actual
            try:
                mode = pos.lstat()
            except OSError:
                self.report("unreadable-dir",ctx,raw)
                return None
            if linklike(mode):
                self.report("link-skipped",ctx,raw)
                return None
            last_file = i==len(w.parts)-1 and kind=="file"
            ok = stat.S_ISREG(mode.st_mode) if last_file else stat.S_ISDIR(mode.st_mode)
            if not ok:
                self.report("wrong-kind",ctx,raw)
                return None
        if kind=="file" and (not w.parts or w.parts[-1]==".."):
            self.report("wrong-kind",ctx,raw)
            return None
        key=pos.relative_to(self.root).as_posix()
        if corrected:
            self.report("case-mismatch",ctx,raw,key)
        return key

    def project(self,path):
        rel = path.relative_to(self.root).as_posix()
        for idx,t in enumerate(parse(path).findall("Targets/Target"),1):
            self.classes["targets"]+=1
            nm=bounded((t.findtext("TargetName") or "(unnamed)").strip())
            target=f"{idx}:{nm}"
            def ctx(field):
                return rel,target,field
            stems=defaultdict(set)
            for g in t.findall("Groups/Group"):
                if g.findtext("GroupOption/CommonProperty/IncludeInBuild")=="0":
                    continue
                for f in g.findall("Files/File"):
                    if f.findtext("FileOption/CommonProperty/IncludeInBuild")=="0":
                        continue
                    self.classes["files"]+=1
                    raw=f.findtext("FilePath","").strip()
                    if not raw:
                        self.report("missing-path-field",ctx("FilePath"))
                        continue
                    resolved=self.resolve(raw,path.parent,ctx("FilePath"),"file")
                    if resolved and PurePosixPath(resolved).suffix.casefold() in (".c",".cpp",".cc",".cxx",".s",".asm"):
                        stems[PurePosixPath(resolved).stem.casefold()].add(resolved)
            for stem,names in sorted(stems.items()):
                if len(names)>1:
                    self.report("object-stem",ctx("FilePath"),stem,", ".join(sorted(names)))
            for node in t.findall("TargetOption/TargetArmAds/*/VariousControls/IncludePath"):
                for raw in (node.text or "").split(";"):
                    if raw.strip():
                        self.classes["include_dirs"]+=1
                        self.resolve(raw,path.parent,ctx("IncludePath"),"directory")
            out=t.find("TargetOption/TargetCommonOption")
            if out is not None and (out.findtext("OutputDirectory") or "").strip():
                folder=self.resolve(out.findtext("OutputDirectory"),path.parent,ctx("OutputDirectory"),"output")
                if folder is not None:
                    name=bounded((out.findtext("OutputName") or "").strip())
                    if name and (PureWindowsPath(name).name!=name or re.search(r'[:/\\$%*?"<>|\x00-\x1f]',name) or name in (".","..")):
                        self.report("unsupported-path",ctx("OutputName"))
                        name=""
                    self.outputs[folder.casefold()].append((ctx("OutputDirectory"),name,folder))

    def overlaps(self):
        for entries in self.outputs.values():
            if len(entries)<2:
                continue
            for c,n,d in entries:
                self.report("shared-output-dir",c,d)
                if n and sum(n.casefold()==other.casefold() for _,other,_ in entries)>1:
                    self.report("output-name-overlap",(c[0],c[1],"OutputName"),n,d)

def run(entry,root):
    entry=Path(os.path.abspath(entry))
    root=Path(os.path.abspath(root)) if root else (entry if stat.S_ISDIR(entry.lstat().st_mode) else entry.parent)
    if linklike(root.lstat()) or not stat.S_ISDIR(root.lstat().st_mode):
        raise Problem("root must be a regular directory, not a link")
    fs=projects(entry,root)
    scan=Scan(root)
    for p in fs:
        try:
            scan.project(p)
        except Problem as e:
            raise Problem(q(p.relative_to(root).as_posix())+": "+str(e))
    scan.overlaps()
    return {"version":VERSION,"projects":len(fs),"counts":dict(scan.classes),"findings":scan.findings}

def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input",help=".uvprojx or unpacked directory (never a ZIP)")
    ap.add_argument("--root",help="handoff boundary; defaults to input folder or project parent")
    ap.add_argument("--json",action="store_true",help="machine-readable report")
    ap.add_argument("--fail-on",choices=("error","warning"),default="error")
    a=ap.parse_args(argv)
    try:
        r=run(a.input,a.root)
    except (OSError,Problem) as e:
        message=str(e) if isinstance(e,Problem) else "unable to open/read input or project tree"
        if a.json:
            print(json.dumps({"version":VERSION,"input_error":message},ensure_ascii=True))
        else:
            print("Input error: "+message,file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(r,indent=2,ensure_ascii=True))
    else:
        for f in r["findings"]:
            print(f["severity"].upper(),f["code"],q(f["project"]),q(f["target"]),f["field"],q(f["reference"]),q(f["detail"]),"-",M[f["code"]])
        print(f'{r["projects"]} project(s); {r["counts"].get("targets",0)} target(s); {len(r["findings"])} finding(s).')
    return int(any(x["severity"]=="error" or a.fail_on=="warning" for x in r["findings"]))

if __name__ == "__main__":
    sys.exit(main())
