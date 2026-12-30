"""Subprocess contract tests. Generated paths/data only; no µVision installation."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

APP = Path(__file__).resolve().parents[1] / "uvhandoff.py"

def cli(*args):
    r = subprocess.run([sys.executable, str(APP), *map(str,args)],capture_output=True,text=True,encoding="utf-8",timeout=10)
    return r.returncode,r.stdout,r.stderr

def add(e,tag,txt=None):
    child=ET.SubElement(e,tag)
    child.text=txt
    return child

def xml(path,targets):
    doc=ET.Element("Project")
    ts=add(doc,"Targets")
    for item in targets:
        t=add(ts,"Target"); add(t,"TargetName",item.get("name","demo"))
        opt=add(t,"TargetOption"); co=add(opt,"TargetCommonOption")
        for k in ("OutputDirectory","OutputName"):
            if k in item: add(co,k,item[k])
        if "includes" in item:
            ad=add(opt,"TargetArmAds"); c=add(ad,"Cads"); v=add(c,"VariousControls")
            add(v,"IncludePath",item["includes"])
        gs=add(t,"Groups"); g=add(gs,"Group"); fs=add(g,"Files")
        if item.get("excluded_group"):
            add(add(add(g,"GroupOption"),"CommonProperty"),"IncludeInBuild","0")
        for raw in item.get("files",[]):
            f=add(fs,"File")
            if isinstance(raw,tuple):
                raw=raw[0]
                add(add(add(f,"FileOption"),"CommonProperty"),"IncludeInBuild","0")
            if raw is not None:
                add(f,"FilePath",raw)
    path.write_bytes(ET.tostring(doc,encoding="utf-8",xml_declaration=True))

class Contract(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name)
        self.root=self.base/"archive";self.root.mkdir()
        self.project=self.root/"MDK"/"a.uvprojx";self.project.parent.mkdir()

    def inspect(self,targets,*flags):
        xml(self.project,targets)
        rc,out,err=cli(self.project,"--root",self.root,"--json",*flags)
        self.assertEqual(err,"")
        return rc,json.loads(out)
    def verdict(self,raw,code,kind="files",**extra):
        item={kind:[raw] if kind=="files" else raw}
        rc,r=self.inspect([item],**extra)
        self.assertEqual([f["code"] for f in r["findings"]],[code])
        return rc,r["findings"][0]
    def put(self,filename):
        f=self.root/filename; f.parent.mkdir(parents=True,exist_ok=True)
        f.write_bytes(b"\x00UNREAD_SOURCE\xff")
        return f
    def test_01_good_example(self):
        self.assertEqual(cli(APP.parent/"examples/good","--fail-on","warning")[0],0)
    def test_02_bad_example_exact(self):
        rc,out,_=cli(APP.parent/"examples/bad","--json")
        self.assertEqual(rc,1)
        self.assertCountEqual([f["code"] for f in json.loads(out)["findings"]],["case-mismatch","missing-file","outside-root","missing-directory","machine-path","shared-output-dir","shared-output-dir","output-name-overlap","output-name-overlap"])
    def test_03_dotdot_within_unpack(self):
        self.put("Firmware/Src/ok.c")
        rc,r=self.inspect([{"files":[r"..\Firmware/Src\ok.c"]}],"--fail-on","warning")
        self.assertEqual((rc,r["findings"]),(0,[]))
    def test_04_missing_not_rescued_by_basename(self):
        self.put("Wrong/ok.c")
        self.assertEqual(self.verdict(r"..\Other\ok.c","missing-file")[0],1)
    def test_05_absolute_does_not_echo(self):
        for ref in [r"C:\ExamplePrivate\hidden.c",r"C:ExamplePrivate\hidden.c",r"\\ExamplePrivate\share\x.c","/ExamplePrivate/file.c",r"\ExamplePrivate\file.c"]:
            with self.subTest(ref=ref):
                rc,f=self.verdict(ref,"machine-path")
                self.assertEqual(rc,0)
                self.assertNotIn("ExamplePrivate",str(f))
    def test_06_outside_not_followed(self):
        f=self.base/"hidden.c";f.write_text("private")
        rc,report=self.inspect([{"files":[r"..\..\hidden.c"]}],"--fail-on","warning")
        self.assertEqual(rc,1); self.assertEqual(report["findings"][0]["code"],"outside-root")
        self.assertNotIn("hidden.c",str(report))
    def test_07_case(self):
        self.put("Drivers/Thing.C")
        _,f=self.verdict(r"..\drivers\thing.c","case-mismatch")
        self.assertEqual(f["detail"],"Drivers/Thing.C")
    def test_08_ambiguous(self):
        a=self.put("MDK/Foo.c");b=self.put("MDK/foo.c")
        if a.samefile(b): self.skipTest("case-insensitive volume")
        self.verdict("Foo.c","ambiguous-case")
    def test_09_source_wrong_kind(self):
        (self.project.parent/"dir").mkdir()
        self.verdict("dir","wrong-kind")
    def test_10_include_wrong_kind(self):
        self.put("MDK/file")
        self.verdict("file","wrong-kind","includes")
    def test_11_tokens_not_expanded(self):
        for raw in ["$(PACK_ROOT)/x","%HOME%/x",r"::$Component\x"]:
            self.verdict(raw,"dynamic-path")
    def test_12_multiple_include_dirs(self):
        (self.root/"h").mkdir()
        _,r=self.inspect([{"includes":"../h; ;../not_here;"}])
        self.assertEqual(r["counts"]["include_dirs"],2)
        self.assertEqual([f["code"] for f in r["findings"]],["missing-directory"])
    def test_13_excluded_not_counted(self):
        rc,r=self.inspect([{"files":[("missing.c",)]},{"files":["other.c"],"excluded_group":True}])
        self.assertEqual((rc,r["findings"]),(0,[]))
    def test_14_no_field(self):
        self.verdict(None,"missing-path-field")
    def test_15_output_names_differ(self):
        _,r=self.inspect([{"OutputDirectory":"obj","OutputName":"first"},{"OutputDirectory":r".\OBJ","OutputName":"other"}])
        self.assertEqual([f["code"] for f in r["findings"]],["shared-output-dir"]*2)
    def test_16_shared_name_but_independent_directory(self):
        _,r=self.inspect([{"OutputDirectory":"obj/a","OutputName":"demo"},{"OutputDirectory":"obj/b","OutputName":"demo"}])
        self.assertEqual(r["findings"],[])
    def test_17_same_stem_distinct_active(self):
        self.put("MDK/a/f.c");self.put("MDK/b/F.cpp")
        _,r=self.inspect([{"files":["a/f.c","b/F.cpp","a/f.c"]}])
        self.assertEqual([f["code"] for f in r["findings"]],["object-stem"])
    def test_18_dir_discovers_several_projects(self):
        for name in ["a","b"]:
            p=self.root/name/"z.uvprojx";p.parent.mkdir();xml(p,[{"OutputDirectory":"../obj","OutputName":"same"}])
        rc,out,_=cli(self.root,"--json","--fail-on","warning")
        r=json.loads(out);self.assertEqual((rc,r["projects"],len(r["findings"])),(1,2,4))
    def test_19_bad_xml_no_partial_clean(self):
        xml(self.project,[{}]); (self.root/"other.uvprojx").write_text("<",encoding="utf-8")
        rc,out,_=cli(self.root,"--json")
        self.assertEqual(rc,2);self.assertIn("input_error",json.loads(out))
    def test_20_entities_not_supported(self):
        self.project.write_text('<!DOCTYPE Project [<!ENTITY abc "unused">]><Project/>',encoding="utf-8")
        self.assertEqual(cli(self.project)[0],2)
    def test_21_bad_encoding(self):
        self.project.write_bytes(b"\xff\xfe<\x00")
        self.assertEqual(cli(self.project)[0],2)
    def test_22_empty_or_non_project(self):
        for data in ("","<NotProject/>","<Project><Targets/></Project>"):
            self.project.write_text(data,encoding="utf-8");self.assertEqual(cli(self.project)[0],2)
    def test_23_not_xml_read_from_sources(self):
        self.put("MDK/Payload.c")
        rc,r=self.inspect([{"files":["Payload.c"]}])
        self.assertEqual((rc,r["findings"]),(0,[]))
    def symlink(self,name,dest,folder=False):
        try: name.symlink_to(dest,target_is_directory=folder)
        except (NotImplementedError,OSError): self.skipTest("symlink privilege not available")
    def test_24_linked_dir_to_outside(self):
        self.symlink(self.project.parent/"linked",self.base,True)
        self.verdict(r"linked\hidden.c","link-skipped")
    def test_25_link_dotdot_not_silently_normalized(self):
        self.symlink(self.project.parent/"linked",self.base,True)
        self.verdict(r"linked\..\missing.c","link-skipped")
    def test_26_linked_project_never_parsed(self):
        outside=self.base/"p.uvprojx"; xml(outside,[{}]);self.symlink(self.project,outside)
        self.assertEqual(cli(self.project,"--root",self.root)[0],2)
        self.assertEqual(cli(self.root)[0],2)
    def test_27_file_selected_outside_boundary(self):
        f=self.base/"other.uvprojx";xml(f,[{}])
        self.assertEqual(cli(f,"--root",self.root)[0],2)
    def test_28_reserved_unsafe_windows_syntax(self):
        for p in ["AUX.c","a:b:c","f?.c","bad./z.c","COM2.txt"]:
            expected="machine-path" if p=="a:b:c" else "unsupported-path"
            self.verdict(p,expected)
    def test_29_namespaced_project(self):
        self.project.write_text('<Project xmlns="urn:synthetic"><Targets><Target><TargetName>中文</TargetName></Target></Targets></Project>',encoding="utf-8")
        self.assertEqual(cli(self.project,"--json")[0],0)
    def test_30_excessive_xml_depth_or_size(self):
        for payload in [b"<a>"*100+b"</a>"*100,b" "*(4194304+1)]:
            self.project.write_bytes(payload)
            self.assertEqual(cli(self.project)[0],2)
    def test_31_json_repeatable(self):
        xml(self.project,[{"files":["x.c"]}])
        self.assertEqual(cli(self.root,"--json"),cli(self.root,"--json"))
    def test_32_no_compiler_or_build_command_executed(self):
        xml(self.project,[{}])
        s=self.project.read_text().replace("</Target>","<BeforeMake><UserProg1Name>NOT_A_REAL_COMMAND</UserProg1Name></BeforeMake></Target>")
        self.project.write_text(s,encoding="utf-8")
        self.assertEqual(cli(self.project)[0],0)
    def test_33_output_is_not_created(self):
        rc,r=self.inspect([{"OutputDirectory":"new/out","OutputName":"result"}])
        self.assertEqual((rc,r["findings"]),(0,[]))
        self.assertFalse((self.project.parent/"new").exists())
    def test_34_zip_not_unpacked(self):
        p=self.root/"p.zip";p.write_bytes(b"PK\x03\x04")
        self.assertEqual(cli(p)[0],2)
    def test_35_dot_as_file(self):
        self.verdict(".","wrong-kind")
    def test_36_missing_output_directory_before_dotdot(self):
        self.verdict("ghost/../out","unsupported-path","OutputDirectory")


    def test_37_case_warning_default_and_strict(self):
        # A Windows filesystem may open this path; portability is a separate
        # policy. The default threshold must not label it a build error.
        self.put("MDK/Actual.c")
        targets=[{"files":["actual.c"]}]
        rc,r=self.inspect(targets)
        self.assertEqual(rc,0)
        self.assertEqual([(f["code"],f["severity"]) for f in r["findings"]],
                         [("case-mismatch","warning")])
        rc,r=self.inspect(targets,"--fail-on","warning")
        self.assertEqual(rc,1)

    def test_38_per_target_exclusion(self):
        # MDK project_projx.xsd: GroupOption / FileOption both contain
        # CommonProperty; each may carry IncludeInBuild. Use explicit 0/1
        # rather than trying to simulate inherited options.
        for kind in ("file","group"):
            with self.subTest(kind=kind):
                xml(self.project,[{"name":"Excluded","files":["optional_pilot.c"]},
                                  {"name":"Included","files":["optional_pilot.c"]}])
                d=ET.parse(self.project)
                for i,t in enumerate(d.getroot().findall("Targets/Target")):
                    group=t.find("Groups/Group")
                    owner=group if kind=="group" else group.find("Files/File")
                    option=ET.Element("GroupOption" if kind=="group" else "FileOption")
                    common=add(option,"CommonProperty")
                    for key,val in (
                        ("UseCPPCompiler","0"),("RVCTCodeConst","0"),("RVCTZI","0"),
                        ("RVCTOtherData","0"),("ModuleSelection","0"),("IncludeInBuild",str(i)),
                        ("AlwaysBuild","0"),("GenerateAssemblyFile","0"),("AssembleAssemblyFile","0"),
                        ("PublicsOnly","0"),("StopOnExitCode","3"),("CustomArgument",""),
                        ("IncludeLibraryModules","")):
                        add(common,key,val)
                    add(option,"GroupArmAds" if kind=="group" else "FileArmAds")
                    if kind=="group":
                        group.insert(0,option)
                    else:
                        owner.append(option)
                d.write(self.project,encoding="utf-8",xml_declaration=True)
                rc,out,err=cli(self.project,"--root",self.root,"--json")
                self.assertEqual((rc,err),(1,""))
                r=json.loads(out)
                self.assertEqual([(f["code"],f["target"],f["reference"]) for f in r["findings"]],
                    [("missing-file","2:Included","optional_pilot.c")])

if __name__=="__main__":
    unittest.main()
