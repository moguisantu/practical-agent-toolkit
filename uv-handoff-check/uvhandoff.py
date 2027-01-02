"""Offline handoff checks for unpacked Keil C51/MDK projects. No third-party imports."""
import argparse
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import stat
import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict

VERSION = "0.2.0"
PROJECT_SUFFIXES = {".uvproj", ".uvprojx"}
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
    "dynamic-path": "Variable/pack token not expanded; verify on the intended Keil installation.",
    "empty-linker-input": "A custom linker input is enabled but no file is configured.",
    "conflicting-toolset": "Both C51 and Arm configuration blocks occur; verify the target toolchain.",
    "toolset-mismatch": "Declared toolset differs from the project configuration block; verify the target toolchain.",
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
    if stat.S_ISREG(st.st_mode) and entry.suffix.lower() in PROJECT_SUFFIXES:
        return [entry]
    if not stat.S_ISDIR(st.st_mode):
        raise Problem("supply a .uvproj or .uvprojx file or unpacked directory")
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
                elif stat.S_ISREG(typ.st_mode) and Path(e.name).suffix.lower() in PROJECT_SUFFIXES:
                    found.append(Path(e.path))
                    if len(found) > 256:
                        raise Problem("over 256 projects; select a narrower input")
    if not found:
        raise Problem("no regular .uvproj or .uvprojx files found")
    return sorted(found, key=lambda p:p.as_posix())

def declared_encoding(text):
    """Read the complete bounded XML declaration, not a truncated prefix."""
    if not re.match(r"<\?xml\s", text):
        return None
    end = text.find("?>")
    if end < 0:
        raise Problem("unterminated XML declaration")
    declaration = text[:end+2]
    if not declaration.isascii():
        raise Problem("non-ASCII XML declaration")
    match = re.search(r'\bencoding\s*=\s*(["\x27])([^"\x27]*)\1', declaration)
    if not match and re.search(r"\bencoding\b", declaration):
        raise Problem("malformed XML encoding declaration")
    return match[2].lower().replace("_", "-") if match else None


def parse(path):
    with path.open("rb") as fp:
        buf = fp.read(MAX_XML+1)
    if len(buf)>MAX_XML:
        raise Problem("project XML exceeds 4 MiB")
    try:
        if buf.startswith((b"\xff\xfe", b"\xfe\xff")):
            src = buf.decode("utf-16")
            enc = declared_encoding(src)
            valid = {"utf-16", "utf-16le", "utf-16-le"} if buf[:2] == b"\xff\xfe" else {"utf-16", "utf-16be", "utf-16-be"}
            if enc is not None and enc not in valid:
                raise Problem("inconsistent UTF-16 XML encoding declaration")
        else:
            codec = "utf-8-sig"
            # The XML declaration itself is ASCII; inspect it fully before
            # decoding the payload. Never guess an undeclared legacy codec.
            prefix = buf[3:] if buf.startswith(b"\xef\xbb\xbf") else buf
            if re.match(rb"<\?xml\s", prefix):
                end = prefix.find(b"?>")
                if end < 0:
                    raise Problem("unterminated XML declaration")
                enc = declared_encoding(prefix[:end+2].decode("ascii"))
                if enc is not None:
                    encodings = {"utf-8": "utf-8-sig", "utf8": "utf-8-sig",
                                 "gbk": "gbk", "gb2312": "gb2312",
                                 "gb18030": "gb18030", "cp936": "gbk",
                                 "us-ascii": "ascii", "ascii": "ascii"}
                    if enc not in encodings or (buf.startswith(b"\xef\xbb\xbf") and encodings[enc] != "utf-8-sig"):
                        raise Problem("unsupported or inconsistent XML encoding declaration")
                    codec = encodings[enc]
            src = buf.decode(codec)
    except UnicodeError:
        raise Problem("invalid project XML encoding")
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
        self.target_details = []
        self.cached_names = 0
        self.references = 0

    def report(self,code,ctx,ref="",detail=""):
        if len(self.findings) >= MAX_ITEMS:
            raise Problem("finding limit exceeded")
        level = "error" if code in ("missing-file","missing-directory","wrong-kind","ambiguous-case","missing-path-field","empty-linker-input") else "warning"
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
        self.references += 1
        if self.references > MAX_ITEMS:
            raise Problem("reference limit exceeded")
        raw = bounded(raw.strip())
        if len(raw) >= 2 and raw.startswith('"') and raw.endswith('"'):
            raw = raw[1:-1]
        if not raw:
            return None
        if '"' in raw:
            self.report("unsupported-path",ctx)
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

    def path_list(self, raw, pr_dir, ctx, count):
        # A semicolon inside a fully quoted literal filename is not a
        # delimiter. Reject unmatched quotes instead of guessing a path.
        fields, start, quote = [], 0, False
        for i, char in enumerate(raw):
            if char == '"':
                quote = not quote
            elif char == ";" and not quote:
                if len(fields) >= MAX_ITEMS:
                    raise Problem("path list limit exceeded")
                fields.append(raw[start:i])
                start = i + 1
        if quote:
            self.report("unsupported-path",ctx)
            return
        fields.append(raw[start:])
        for field in fields:
            if field.strip():
                self.classes[count] += 1
                self.resolve(field,pr_dir,ctx,"directory")

    def target_config(self, target, pr_dir, ctx):
        option = target.find("TargetOption")
        if option is None:
            option = ET.Element("TargetOption")
        common = option.find("TargetCommonOption")
        if common is None:
            common = ET.Element("TargetCommonOption")
        c51 = option.find("Target51")
        arm = option.find("TargetArmAds")
        declared = bounded((target.findtext("ToolsetName") or "").strip())
        family = "unknown"
        if c51 is not None and arm is not None:
            self.report("conflicting-toolset",ctx("ToolsetName"))
            family = "conflicting"
        elif c51 is not None:
            family = "c51"
        elif arm is not None:
            family = "arm"
        elif re.search(r"\b(?:MCS[- ]?51|C51)\b",declared,re.I):
            family = "c51"
        elif re.search(r"\bARM(?:[- ]?ADS)?\b",declared,re.I):
            family = "arm"
        # Toolset/compiler values are inventory, not proof that tools or
        # device packs exist. Avoid dumping arbitrary CPU text or local paths.
        def label(raw):
            s = bounded((raw or "").strip())
            return s if re.fullmatch(r"[\w .()+-]{1,200}",s) else ("[withheld]" if s else "")
        declared_c51 = bool(re.search(r"\b(?:MCS[- ]?51|C51)\b",declared,re.I))
        declared_arm = bool(re.search(r"\bARM(?:[- ]?ADS)?\b",declared,re.I))
        if (family == "c51" and declared_arm) or (family == "arm" and declared_c51):
            self.report("toolset-mismatch",ctx("ToolsetName"))
        build_version = target.findtext("pCCUsed","").strip()
        # pCCUsed commonly contains "5060960::V5.06 ...::ARMCC"; retain just
        # the first numeric code, never installation path text.
        match = re.match(r"(\d{1,12})(?:::|$)", build_version)
        use_ac6 = target.findtext("uAC6","").strip()
        project, name, _ = ctx("")
        if len(self.target_details) >= MAX_ITEMS:
            raise Problem("target inventory limit exceeded")
        self.target_details.append(dict(project=project,target=name,family=family,
            toolset=label(declared),device=label(common.findtext("Device")),
            vendor=label(common.findtext("Vendor")),pack_id=label(common.findtext("PackID")),
            compiler_code=match[1] if match else "",
            arm_compiler="6" if family == "arm" and use_ac6 == "1" else "not-6" if family == "arm" and use_ac6 == "0" else ""))
        # Inspect only explicit path fields, not raw flags or vendor-managed
        # startup/register templates. Both C and assembler lists use semicolons.
        for node in option.findall("TargetArmAds/*/VariousControls/IncludePath") + option.findall("Target51/*/VariousControls/IncludePath"):
            self.path_list(node.text or "",pr_dir,ctx("IncludePath"),"include_dirs")
        include = common.findtext("IncludePath")
        if include:
            self.path_list(include,pr_dir,ctx("TargetCommonOption/IncludePath"),"include_dirs")
        library = common.findtext("LibraryPath")
        if library:
            self.path_list(library,pr_dir,ctx("LibraryPath"),"library_dirs")

        def explicit(link, tag, enabled=True, required=False):
            if not enabled:
                return
            ref = (link.findtext(tag) or "").strip()
            if ref in ("", '""'):
                if required:
                    self.report("empty-linker-input",ctx(tag))
                return
            self.classes["linker_files"] += 1
            self.resolve(ref,pr_dir,ctx(tag),"file")

        ld = option.find("TargetArmAds/LDads")
        if ld is not None:
            # umfTarg=1 asks µVision to generate its own scatter file; a
            # previously saved ScatterFile value is then inactive.
            explicit(ld,"ScatterFile",ld.findtext("umfTarg","").strip()!="1")
            use_file = ld.findtext("useFile","").strip()
            explicit(ld,"LinkerInputFile",use_file!="0",required=use_file=="1")
            paths = ld.findtext("IncludeLibsPath")
            if paths:
                self.path_list(paths,pr_dir,ctx("IncludeLibsPath"),"library_dirs")
        lx = option.find("Target51/Lx51")
        if lx is not None:
            use_file = lx.findtext("useFile","").strip()
            explicit(lx,"LinkerCmdFile",use_file!="0",required=use_file=="1")

    def project(self,path):
        rel = path.relative_to(self.root).as_posix()
        for idx,t in enumerate(parse(path).findall("Targets/Target"),1):
            self.classes["targets"]+=1
            nm=bounded((t.findtext("TargetName") or "(unnamed)").strip())
            target=f"{idx}:{nm}"
            def ctx(field):
                return rel,target,field
            stems=defaultdict(set)
            for gi,g in enumerate(t.findall("Groups/Group"),1):
                if (g.findtext("GroupOption/CommonProperty/IncludeInBuild") or "").strip()=="0":
                    continue
                for node in g.findall("GroupOption/GroupArmAds/*/VariousControls/IncludePath") + g.findall("GroupOption/Group51/*/VariousControls/IncludePath"):
                    self.path_list(node.text or "",path.parent,ctx(f"Group[{gi}]/IncludePath"),"include_dirs")
                for fi,f in enumerate(g.findall("Files/File"),1):
                    if (f.findtext("FileOption/CommonProperty/IncludeInBuild") or "").strip()=="0":
                        continue
                    for node in f.findall("FileOption/FileArmAds/*/VariousControls/IncludePath") + f.findall("FileOption/File51/*/VariousControls/IncludePath"):
                        self.path_list(node.text or "",path.parent,ctx(f"Group[{gi}]/File[{fi}]/IncludePath"),"include_dirs")
                    self.classes["files"]+=1
                    raw=f.findtext("FilePath","").strip()
                    if raw in ("",'""'):
                        self.report("missing-path-field",ctx("FilePath"))
                        continue
                    resolved=self.resolve(raw,path.parent,ctx("FilePath"),"file")
                    if resolved and PurePosixPath(resolved).suffix.casefold() in (".c",".cpp",".cc",".cxx",".s",".asm",".a51"):
                        stems[PurePosixPath(resolved).stem.casefold()].add(resolved)
            for stem,names in sorted(stems.items()):
                if len(names)>1:
                    self.report("object-stem",ctx("FilePath"),stem,", ".join(sorted(names)))
            self.target_config(t,path.parent,ctx)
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
            names = Counter(n.casefold() for _,n,_ in entries if n)
            for c,n,d in entries:
                self.report("shared-output-dir",c,d)
                if n and names[n.casefold()]>1:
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
    return {"version":VERSION,"projects":len(fs),"counts":dict(scan.classes),"targets":scan.target_details,"findings":scan.findings}

def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--version",action="version",version=VERSION)
    ap.add_argument("input",help=".uvproj, .uvprojx, or unpacked directory (never a ZIP)")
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
        for t in r["targets"]:
            print("TARGET",q(t["project"]),q(t["target"]),t["family"],
                  "device="+q(t["device"]), "toolset="+q(t["toolset"]),
                  "pack="+q(t["pack_id"]), "ARM compiler="+q(t["arm_compiler"]))
        for f in r["findings"]:
            print(f["severity"].upper(),f["code"],q(f["project"]),q(f["target"]),f["field"],q(f["reference"]),q(f["detail"]),"-",M[f["code"]])
        print(f'{r["projects"]} project(s); {r["counts"].get("targets",0)} target(s); {len(r["findings"])} finding(s).')
    return int(any(x["severity"]=="error" or a.fail_on=="warning" for x in r["findings"]))

if __name__ == "__main__":
    sys.exit(main())
