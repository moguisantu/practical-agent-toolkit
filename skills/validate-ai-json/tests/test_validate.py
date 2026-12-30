"""Synthetic cases only; invoke with Python -B -m unittest discover -s tests."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import validate as v


def check(data, schema=None, unwrap=False):
    return v.evaluate(data if isinstance(data, bytes) else data.encode("utf-8"),
                      None if schema is None else json.dumps(schema).encode("utf-8"), unwrap)


class Syntax(unittest.TestCase):
    def test_scalars_and_unicode(self):
        for s in ['"泉州"', 'true', 'null', '9e1', '[]', '{}']:
            with self.subTest(s=s):
                self.assertEqual(check(s)["checked"], "syntax_only")

    def test_duplicate_no_keys_echoed(self):
        out = check('[{"first":"SECRET_VALUE","first":0}]')
        self.assertEqual((out["error"]["code"], out["error"]["pointer"], out["error"]["pathRedacted"]),
                         ("duplicate_key", "/0", True))
        self.assertNotIn("SECRET_VALUE", str(out))
        self.assertNotIn('"first"', json.dumps(out))

    def test_json_escaped_equivalent_keys(self):
        self.assertEqual(check(r'{"id":1,"\u0069d":2}')["error"]["code"], "duplicate_key")

    def test_nonfinite(self):
        for n in ["NaN", "Infinity", "-Infinity"]:
            with self.subTest(n=n):
                self.assertEqual(check("[" + n + "]")["error"]["pointer"], "/0")

    def test_truncated(self):
        for s in ['{"amount":', '[1,2', '"missing']:
            self.assertEqual(check(s)["error"]["code"], "incomplete_or_invalid")

    def test_location(self):
        e = check('{\r\n"a": !}')["error"]
        self.assertEqual((e["line"], e["column"]), (2, 6))

    def test_tail(self):
        self.assertEqual(check('{} outside')["error"]["code"], "trailing_content")
        self.assertEqual(check('true false')["error"]["code"], "trailing_content")

    def test_fence(self):
        f = '```json\r\n{"ok":true}\r\n```'
        self.assertEqual(check(f)["error"]["code"], "markdown_fence")
        self.assertTrue(check(f, unwrap=True)["unwrappedFence"])
        self.assertEqual(check(f + '\nnotes', unwrap=True)['status'], 'invalid')
        self.assertEqual(check('notes\n' + f, unwrap=True)['status'], 'invalid')
        self.assertEqual(check('```JSON\n[\n```', unwrap=True)['error']['coordinates'], 'unwrapped_json')

    def test_encoding(self):
        for data, code in [(b'\xff', 'invalid_utf8'), (b'\xef\xbb\xbf{}', 'utf8_bom'),
                           (br'"\ud800"', 'unpaired_surrogate')]:
            self.assertEqual(check(data)["error"]["code"], code)
        self.assertEqual(check(br'"\ud83d\ude42"')["status"], "valid")

    def test_limits(self):
        for s, code in [(b' ' * (v.MAX_BYTES + 1), "size_limit"),
                        ('[' * 65 + ']' * 65, 'depth_limit'),
                        ('[' + '0,' * v.MAX_NODES + '0]', 'node_limit'),
                        ('1e301', 'number_limit'), ('9'*129, 'number_limit')]:
            out = check(s)
            self.assertEqual((out['status'],out['error']['code']),('not_checked',code))

    def test_braces_in_strings(self):
        self.assertEqual(check(json.dumps('"' + '['*200))['status'], 'valid')


class Schema(unittest.TestCase):
    def test_nested_exact_pointer(self):
        schema = {"type":"object", "properties":{"a/b~":{"type":"array","items":{"type":"integer"}}}}
        out = check('{"a/b~":[1,"PRIVATE"]}',schema)
        self.assertEqual(out['error']['pointer'],'/a~1b~0/1')
        self.assertEqual(out['error']['expectedType'],'integer')
        self.assertNotIn('PRIVATE',str(out))

    def test_required_missing_and_no_coercion(self):
        schema = {"required":["q"],"properties":{"q":{"type":"integer","default":42}}}
        out = check('{}',schema)
        self.assertEqual(out['error']['missingPointer'],'/q')
        self.assertIn('/q',out['correctionPrompt'])
        self.assertEqual(check('{"q":"2"}',schema)['status'],'invalid')
        self.assertEqual(check('{"q":true}',schema)['status'],'invalid')

    def test_known_and_unknown(self):
        schema = {"properties":{"id":{}}, "additionalProperties":{"type":"integer"}}
        self.assertEqual(check('{"id":1,"id":2}',schema)['error']['pointer'],'/id')
        out = check('{"PRIVATE_NAME":"PRIVATE_VALUE"}',schema)
        self.assertEqual(out['error']['pointer'],'')
        self.assertTrue(out['error']['pathRedacted'])
        self.assertNotIn('PRIVATE',str(out))

    def test_local_and_external_references(self):
        self.assertEqual(check('4',{'$defs':{'n':{'type':'number'}},'$ref':'#/$defs/n'})['status'],'valid')
        for ref, code in [('https://example.invalid/schema','reference_policy'),
                          ('file:///not-a-file','reference_policy'),('#/$defs/missing','unresolved_ref')]:
            with mock.patch('socket.socket',side_effect=AssertionError("network")):
                self.assertEqual(check('{}',{'allOf':[{'$ref':ref}]})['error']['code'],code)
        self.assertEqual(check('null',{'$dynamicRef':'#anchor'})['status'],'not_checked')

    def test_literal_ref_in_data_is_not_schema(self):
        self.assertEqual(check('{"$ref":"literal"}',{'const':{'$ref':'literal'}})['status'],'valid')

    def test_decimal_exactness(self):
        self.assertEqual(check('0.3',{'multipleOf':0.1})['status'],'valid')
        self.assertEqual(check('2.0',{'type':'integer'})['status'],'valid')
        self.assertEqual(check('2.1',{'type':'integer'})['status'],'invalid')
        self.assertEqual(check('0.30000000000000000001',{'multipleOf':0.1})['status'],'invalid')

    def test_boolean_and_annotation(self):
        self.assertEqual(check('"not a date"',{'format':'date'})['status'],'valid')
        self.assertEqual(check('false',False)['status'],'invalid')
        self.assertEqual(check('false',True)['status'],'valid')

    def test_invalid_schema(self):
        for schema in [{'type':3}, [], {'$schema':'https://different.invalid/schema'}]:
            self.assertEqual(check('{}',schema)['status'],'not_checked')

    def test_optional_dependency_is_not_silent(self):
        with mock.patch('validate.version',return_value='0'):
            self.assertEqual(check('{}',{})['error']['code'],'dependency')
            self.assertEqual(check('{}')['checked'],'syntax_only')


class CLI(unittest.TestCase):
    def launch(self, *args, data=None):
        p = subprocess.run([sys.executable,'-B',str(ROOT/'scripts'/'validate.py'),*map(str,args)],
                           input=data, capture_output=True, timeout=15)
        self.assertEqual(p.stderr,b'')
        return p.returncode, json.loads(p.stdout)

    def test_examples_receipt(self):
        schema = ROOT/'examples'/'receipt.schema.json'
        ok = self.launch(ROOT/'examples'/'valid.json','--schema',schema)
        self.assertEqual((ok[0],ok[1]['checked']),(0,'syntax_and_schema'))
        bad = self.launch(ROOT/'examples'/'wrong-type.json','--schema',schema)
        self.assertEqual((bad[0],bad[1]['error']['pointer']),(1,'/items/0/quantity'))

    def test_unicode_file_stdin_and_errors(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'收据 输入.json'
            path.write_bytes('{"名":"称"}\r\n'.encode('utf-8'))
            self.assertEqual(self.launch(path)[0],0)
            self.assertEqual(self.launch('-' , data=b'1 2')[0],1)
            self.assertEqual(self.launch(Path(d)/'absent')[0],2)

    def test_recursive_schema_is_indeterminate(self):
        with tempfile.TemporaryDirectory() as d:
            schema = Path(d)/'cyclic.json'
            schema.write_text('{"$ref":"#/$defs/a","$defs":{"a":{"$ref":"#/$defs/a"}}}',encoding='utf-8')
            code, report = self.launch('-','--schema',schema, data=b'{}')
            self.assertEqual((code,report['status']),(2,'not_checked'))

    def test_nonfatal_dependency_warning_stays_private(self):
        # CPython warns about this syntactically accepted nested-set pattern.
        # Check schema validation via the actual CLI; stderr must remain empty.
        with tempfile.TemporaryDirectory() as d:
            schema = Path(d)/"PRIVATE_SCHEMA_PATH.json"
            schema.write_text('{"pattern":"[[a]"}', encoding="utf-8")
            code, report = self.launch("-", "--schema", schema, data=b'"a"')
            self.assertEqual((code,report["status"]),(0,"valid"))
            self.assertNotIn("PRIVATE_SCHEMA_PATH",str(report))

    def test_worker_closed_pipe_is_not_a_traceback(self):
        conn = mock.Mock()
        conn.send.side_effect=BrokenPipeError("PRIVATE_DATA")
        v.worker(conn,b'{}',None,False)
        conn.send.assert_called_once()
        conn.close.assert_called_once()

    def test_cli_byte_depth_boundaries(self):
        for data in [b" "*(v.MAX_BYTES-2)+b"{}",b"["*v.MAX_DEPTH+b"0"+b"]"*v.MAX_DEPTH]:
            code, report=self.launch("-",data=data)
            self.assertEqual((code,report["status"]),(0,"valid"))
        for data,reason in [(b" "*v.MAX_BYTES+b"{}","size_limit"),
                            (b"["*(v.MAX_DEPTH+1)+b"0"+b"]"*(v.MAX_DEPTH+1),"depth_limit")]:
            code, report=self.launch("-",data=data)
            self.assertEqual((code,report["error"]["code"]),(2,reason))


if __name__ == '__main__':
    unittest.main()
