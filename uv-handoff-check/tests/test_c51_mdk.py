"""Cross-toolchain CLI regression cases. All inputs are synthetic."""
from pathlib import Path
import json
import tempfile
import unittest
import xml.etree.ElementTree as ET

from test_contract import APP, cli, add


class CrossToolchain(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.p = self.root / "project" / "Demo.uvproj"
        self.p.parent.mkdir()
        self.doc = ET.Element("Project")
        self.targets = add(self.doc, "Targets")

    def make_target(self, family="c51", name="Debug", device=None):
        t = add(self.targets, "Target")
        add(t, "TargetName", name)
        add(t, "ToolsetName", "MCS-51" if family == "c51" else "ARM-ADS")
        if family == "arm":
            add(t, "pCCUsed", "6210000::V6.21::ARMCLANG")
            add(t, "uAC6", "1")
        opt = add(t,"TargetOption")
        common = add(opt,"TargetCommonOption")
        add(common,"Device",device or ("STC89C52RC" if family == "c51" else "STM32F103RB"))
        add(common,"Vendor","STC" if family == "c51" else "STMicroelectronics")
        if family == "arm":
            add(common,"PackID","Keil.STM32F1xx_DFP.2.4.0")
        ctrl=add(opt,"Target51" if family=="c51" else "TargetArmAds")
        c = add(add(ctrl,"C51" if family=="c51" else "Cads"),"VariousControls")
        asm = add(add(ctrl,"Ax51" if family=="c51" else "Aads"),"VariousControls")
        ld = add(ctrl,"Lx51" if family=="c51" else "LDads")
        group = add(add(t,"Groups"),"Group")
        files=add(group,"Files")
        return t, common, c, asm, ld, group, files

    def put(self, name, data=b"synthetic file; never executed"):
        p=self.root/name
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_bytes(data)
        return p

    def file(self, files, raw):
        f=add(files,"File")
        add(f,"FilePath",raw)
        return f

    def save(self, encoding="utf-8", p=None):
        ET.ElementTree(self.doc).write(p or self.p,encoding=encoding,xml_declaration=True)

    def scan(self, path=None, flag=(), save=True, encoding="utf-8"):
        if save:self.save(encoding)
        rc, stdout, stderr = cli(path or self.p, "--root",self.root,"--json",*flag)
        self.assertEqual(stderr,"")
        return rc,json.loads(stdout)

    def codes(self, report):
        return [x["code"] for x in report["findings"]]

    def test_c51_good_handoff(self):
        _,common,c,asm,ld,_,files=self.make_target()
        add(c,"IncludePath","../inc")
        add(asm,"IncludePath","../inc")
        add(common,"StartupFile",'"LIB\\STARTUP.A51" ("Standard 8051 Startup Code")')
        add(common,"OutputName","demo")
        add(common,"OutputDirectory","obj/Debug")
        add(ld,"useFile","1");add(ld,"LinkerCmdFile","../link/custom.lin")
        self.put("inc/header.h");self.put("link/custom.lin")
        self.put("src/main.c");self.put("src/STARTUP.A51")
        self.file(files,"../src/main.c");self.file(files,"../src/STARTUP.A51")
        rc,r=self.scan(flag=("--fail-on","warning"))
        self.assertEqual((rc,r["findings"]), (0,[]))
        self.assertEqual((r["projects"],r["counts"]["include_dirs"],r["counts"]["linker_files"]),(1,2,1))
        self.assertEqual(r["targets"][0]["family"],"c51")
        self.assertEqual(r["targets"][0]["device"],"STC89C52RC")
        self.assertEqual(r["targets"][0]["arm_compiler"],"")
        self.assertFalse((self.p.parent/"obj").exists())

    def test_c51_missing_includes_linker_and_source(self):
        _,_,c,asm,ld,_,files=self.make_target()
        add(c,"IncludePath","../cinc");add(asm,"IncludePath","../asminc")
        add(ld,"useFile","1");add(ld,"LinkerCmdFile","missing.lin")
        self.file(files,"main.c")
        rc,r=self.scan()
        self.assertEqual(rc,1)
        self.assertCountEqual(self.codes(r),["missing-directory"]*2+["missing-file"]*2)
        self.assertIn("LinkerCmdFile",[f["field"] for f in r["findings"]])

    def test_ignore_inactive_c51_linker(self):
        _,_,_,_,ld,_,_=self.make_target()
        add(ld,"useFile","0");add(ld,"LinkerCmdFile","stale.lin")
        self.assertEqual(self.scan()[1]["findings"],[])

    def test_required_linker_input_is_empty(self):
        _,_,_,_,ld,_,_=self.make_target()
        add(ld,"useFile","1")
        rc,r=self.scan()
        self.assertEqual((rc,self.codes(r)),(1,["empty-linker-input"]))

    def test_mdk_explicit_scatter_and_library_paths(self):
        self.p=self.p.with_suffix(".uvprojx")
        _,_,c,_,ld,_,files=self.make_target("arm")
        add(c,"IncludePath","../inc")
        add(ld,"umfTarg","0");add(ld,"ScatterFile","../link/application.sct")
        add(ld,"useFile","1");add(ld,"LinkerInputFile","../link/extra.lnp")
        add(ld,"IncludeLibsPath","../libs")
        add(ld,"IncludeLibs","toolchain-provided.lib")  # not a package-local path
        self.put("src/main.c");self.file(files,"../src/main.c")
        self.put("inc/demo.h");self.put("libs/vendor.lib")
        self.put("link/application.sct");self.put("link/extra.lnp")
        rc,r=self.scan(flag=("--fail-on","warning"))
        self.assertEqual((rc,r["findings"]), (0,[]))
        self.assertEqual((r["counts"]["linker_files"],r["counts"]["library_dirs"]),(2,1))
        t=r["targets"][0]
        self.assertEqual((t["family"],t["device"],t["pack_id"],t["arm_compiler"],t["compiler_code"]),
                         ("arm","STM32F103RB","Keil.STM32F1xx_DFP.2.4.0","6","6210000"))

    def test_mdk_missing_active_files_but_inactive_ignored(self):
        self.p=self.p.with_suffix(".uvprojx")
        _,_,_,_,a,_,_=self.make_target("arm",name="Manual")
        add(a,"umfTarg","0");add(a,"ScatterFile","missing.sct")
        add(a,"useFile","1");add(a,"LinkerInputFile","missing.lnp")
        _,_,_,_,b,_,_=self.make_target("arm",name="Auto")
        add(b,"umfTarg","1");add(b,"ScatterFile","generated.sct")
        add(b,"useFile","0");add(b,"LinkerInputFile","stale.lnp")
        rc,r=self.scan()
        self.assertEqual(rc,1)
        self.assertEqual([(x["target"],x["field"],x["code"]) for x in r["findings"]],
                         [("1:Manual","ScatterFile","missing-file"),("1:Manual","LinkerInputFile","missing-file")])

    def test_quote_aware_include_lists(self):
        _,_,c,_,_,_,_=self.make_target()
        self.put("inc;rev2/abc.h")
        self.put("plain/abc.h")
        add(c,"IncludePath",'"../inc;rev2";../plain;')
        rc,r=self.scan()
        self.assertEqual((rc,r["findings"],r["counts"]["include_dirs"]),(0,[],2))

    def test_unclosed_quote_is_not_guessed(self):
        _,_,c,_,_,_,_=self.make_target()
        add(c,"IncludePath",'"../unclosed;../hidden')
        rc,r=self.scan(flag=("--fail-on","warning"))
        self.assertEqual((rc,self.codes(r)),(1,["unsupported-path"]))
        self.assertNotIn("hidden",str(r))

    def test_group_file_explicit_include_paths(self):
        t,_,_,_,_,g,files=self.make_target("arm")
        f=self.file(files,"main.c");self.put("project/main.c")
        inc=add(add(add(add(add(g,"GroupOption"),"GroupArmAds"),"Cads"),"VariousControls"),"IncludePath","missing-group")
        inc2=add(add(add(add(add(f,"FileOption"),"FileArmAds"),"Cads"),"VariousControls"),"IncludePath","missing-file")
        rc,r=self.scan()
        self.assertEqual(rc,1)
        self.assertEqual([(a["field"],a["code"]) for a in r["findings"]],
                         [("Group[1]/IncludePath","missing-directory"),("Group[1]/File[1]/IncludePath","missing-directory")])
        # Excluded group must not emit any path warnings.
        add(add(g.find("GroupOption"),"CommonProperty"),"IncludeInBuild","0")
        self.assertEqual(self.scan()[1]["findings"],[])

    def test_c51_duplicate_asm_stems(self):
        _,_,_,_,_,_,files=self.make_target()
        self.put("a/BOOT.A51");self.put("b/boot.a51")
        self.file(files,"../a/BOOT.A51");self.file(files,"../b/boot.a51")
        self.assertEqual(self.codes(self.scan()[1]),["object-stem"])

    def test_two_formats_case_insensitive_discovery(self):
        self.make_target()
        self.save(p=self.p.with_name("A.UVPROJ"))
        self.targets.clear()
        self.make_target("arm")
        self.save(p=self.p.with_name("B.uvprojx"))
        rc,r=self.scan(path=self.root,save=False)
        self.assertEqual((rc,r["projects"],[t["family"] for t in r["targets"]]),(0,2,["c51","arm"]))

    def test_utf16_and_bom_chinese_names(self):
        _,_,_,_,_,_,files=self.make_target(name="中文")
        self.file(files,"程序.c");self.put("project/程序.c")
        for enc in ("utf-16","utf-8-sig"):
            if enc=="utf-8-sig":
                self.p.write_bytes(b"\xef\xbb\xbf"+ET.tostring(self.doc,encoding="utf-8",xml_declaration=True))
                rc,r=self.scan(save=False)
            else: rc,r=self.scan(encoding=enc)
            self.assertEqual((rc,r["findings"],r["targets"][0]["target"]),(0,[],"1:中文"))

    def test_declared_gbk(self):
        _,_,_,_,_,_,files=self.make_target(name="交接")
        self.file(files,"程序.c");self.put("project/程序.c")
        self.p.write_bytes(('<?xml version="1.0" encoding="GBK"?>'+ET.tostring(self.doc,encoding="unicode")).encode("gbk"))
        rc,r=self.scan(save=False)
        self.assertEqual((rc,r["findings"]),(0,[]))

    def test_dtd_rejected_in_utf16_and_gbk(self):
        for encoding in ("utf-16","gbk"):
            payload=f'<?xml version="1.0" encoding="{encoding}"?><!DOCTYPE Project [<!ENTITY a "bad">]><Project><Targets><Target/></Targets></Project>'
            self.p.write_bytes(payload.encode(encoding))
            rc,r=self.scan(save=False)
            self.assertEqual(rc,2)
            self.assertIn("DTD/entity",r["input_error"])

    def test_unknown_or_inconsistent_encoding(self):
        for declaration in ("utf-32","cp1251","utf-16","x.foo","utf 8"):
            self.p.write_bytes(f'<?xml version="1.0" encoding="{declaration}"?><Project><Targets><Target/></Targets></Project>'.encode())
            rc,r=self.scan(save=False)
            self.assertEqual(rc,2)

    def test_inconsistent_utf16_bom_declaration(self):
        xml='<?xml version="1.0" encoding="UTF-8"?><Project><Targets><Target/></Targets></Project>'
        self.p.write_bytes(xml.encode("utf-16"))
        rc,r=self.scan(save=False)
        self.assertEqual(rc,2)
        self.assertIn("inconsistent",r["input_error"])

    def test_path_list_resource_limit(self):
        _,_,c,_,_,_,_=self.make_target()
        add(c,"IncludePath",";"*100001)
        rc,r=self.scan()
        self.assertEqual(rc,2)
        self.assertIn("path list limit",r["input_error"])

    def test_required_linker_input_quoted_empty(self):
        _,_,_,_,ld,_,_=self.make_target()
        add(ld,"useFile","1")
        add(ld,"LinkerCmdFile",'""')
        rc,r=self.scan()
        self.assertEqual((rc,self.codes(r)),(1,["empty-linker-input"]))

    def test_absolute_linker_and_outside_library_withheld(self):
        _,_,_,_,ld,_,_=self.make_target("arm")
        add(ld,"ScatterFile","C:\\Private\\scatter.sct")
        add(ld,"IncludeLibsPath","../../PRIVATE")
        rc,r=self.scan(flag=("--fail-on","warning"))
        self.assertEqual(rc,1)
        self.assertCountEqual(self.codes(r),["machine-path","outside-root"])
        self.assertNotIn("Private",str(r));self.assertNotIn("PRIVATE",str(r))

    def test_conflicting_declared_toolset(self):
        t,_,_,_,_,_,_=self.make_target("arm")
        t.find("ToolsetName").text="MCS-51"
        rc,r=self.scan()
        self.assertEqual((rc,self.codes(r)),(0,["toolset-mismatch"]))
        add(t.find("TargetOption"),"Target51")
        self.assertEqual(self.codes(self.scan()[1]),["conflicting-toolset"])

    def test_metadata_is_not_a_local_path_probe(self):
        _,c,_,_,_,_,_=self.make_target()
        c.find("Device").text="C:\\DoNotExpose\\Private"
        add(c,"PackURL","https://example.invalid/private")
        rc,r=self.scan()
        self.assertEqual((rc,r["findings"],r["targets"][0]["device"]),(0,[],"[withheld]"))
        self.assertNotIn("Private",str(r));self.assertNotIn("example.invalid",str(r))

    def test_shipped_example(self):
        example=APP.parent/"examples/c51"
        rc,out,err=cli(example,"--json","--fail-on","warning")
        self.assertEqual((rc,err),(0,""))
        r=json.loads(out)
        self.assertEqual((r["targets"][0]["device"],r["findings"]),("STC89C52RC",[]))

    def test_long_xml_declaration_supported_and_rejected(self):
        _,_,_,_,_,_,files=self.make_target(name="中文")
        self.file(files,"程序.c");self.put("project/程序.c")
        body=ET.tostring(self.doc,encoding="unicode")
        prefix='<?xml version="1.0"'+" "*400
        for enc in ("cp1251","utf-16"):
            self.p.write_bytes((prefix+f'encoding="{enc}"?>'+body).encode("utf-8"))
            rc,r=self.scan(save=False)
            self.assertEqual(rc,2);self.assertIn("encoding",r["input_error"])
        self.p.write_bytes((prefix+'encoding="cp1251"?>'+body).encode("utf-16"))
        rc,r=self.scan(save=False)
        self.assertEqual(rc,2);self.assertIn("encoding",r["input_error"])
        self.p.write_bytes((prefix+'encoding="GBK"?>'+body).encode("gbk"))
        self.assertEqual(self.scan(save=False)[1]["targets"][0]["target"],"1:中文")
        self.p.write_bytes(b"\xef\xbb\xbf"+(prefix+'encoding="GBK"?>'+body).encode("gbk"))
        self.assertEqual(self.scan(save=False)[0],2)

    def test_whitespace_exclusion_group_and_file(self):
        _,_,_,_,_,g,files=self.make_target()
        f=self.file(files,"not-needed.c")
        add(add(add(f,"FileOption"),"CommonProperty"),"IncludeInBuild"," 0 ")
        self.assertEqual(self.scan()[1]["findings"],[])
        self.file(files,"also-not-needed.c")
        add(add(add(g,"GroupOption"),"CommonProperty"),"IncludeInBuild"," 0 ")
        self.assertEqual(self.scan()[1]["findings"],[])

    def test_version_cli(self):
        rc,out,err=cli("--version")
        self.assertEqual((rc,out.strip(),err),(0,"0.2.0",""))


if __name__=="__main__":
    unittest.main()
