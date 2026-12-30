#!/usr/bin/env python3
"""Validate a model's JSON response without echoing its values or executing its content."""
import argparse
from decimal import Decimal
from fractions import Fraction
from importlib.metadata import PackageNotFoundError, version
import json
from multiprocessing import get_context
import re
import sys
import warnings

MAX_BYTES, MAX_DEPTH, MAX_NODES = 1_048_576, 64, 60_000
MAX_SCHEMA, TIMEOUT = 131_072, 8
DIALECT = "https://json-schema.org/draft/2020-12/schema"
PIN = "4.26.0"


class Failure(Exception):
    def __init__(self, code, hint, **details):
        self.report = dict(code=code, hint=hint, **details)


class Pairs(list):
    """Preserve duplicates until traversal has the enclosing location."""


BAD_NUMBER = object()


def ptr(parts):
    return "".join("/" + str(p).replace("~", "~0").replace("/", "~1") for p in parts)


def location(path, public):
    # A truncated pointer still refers to a real ancestor; never manufacture a key.
    prefix = []
    for item in path:
        if isinstance(item, str) and item not in public:
            return dict(pointer=ptr(prefix), pathRedacted=True)
        prefix.append(item)
    return dict(pointer=ptr(prefix), pathRedacted=False)


def number(s):
    if len(s) > 128 or ("e" in s.lower() and abs(int(s.lower().split("e")[1])) > 300):
        raise Failure("number_limit", "Use at most 128 numeric characters and an exponent within ±300.")
    f = Fraction(Decimal(s))
    return f.numerator if f.denominator == 1 else f


def decode(raw, public, limit, unwrap=False):
    if len(raw) > limit:
        raise Failure("size_limit", "Reduce document size before checking.", limitBytes=limit)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as e:
        raise Failure("invalid_utf8", "Export valid UTF-8.", byteOffset=e.start) from None
    if text.startswith("\ufeff"):
        raise Failure("utf8_bom", "Export UTF-8 without BOM.")
    lead = text.strip(" \r\t\n")
    wrapped = False
    if lead.startswith("```"):
        # Exactly one full JSON fence; do not fish JSON out of mixed prose.
        lines = lead.split("\n")
        if (not unwrap or len(lines) < 3 or lines[0].rstrip("\r").lower() not in {"```json", "```"}
                or lines[-1].rstrip("\r") != "```"):
            raise Failure("markdown_fence", "Return bare JSON without code fences or prose.")
        text, wrapped = "\n".join(lines[1:-1]), True
    depth = 0
    quoted = escaped = False
    for c in text:
        if quoted:
            if escaped:
                escaped = False
            elif c == "\\":
                escaped = True
            elif c == '"':
                quoted = False
        elif c == '"':
            quoted = True
        elif c in "[{":
            depth += 1
            if depth > MAX_DEPTH:
                raise Failure("depth_limit", "Reduce nesting.", maxDepth=MAX_DEPTH)
        elif c in "]}":
            depth = max(0, depth - 1)
    try:
        tree = json.loads(text, object_pairs_hook=Pairs, parse_float=number,
                          parse_int=number, parse_constant=lambda _: BAD_NUMBER)
    except json.JSONDecodeError as e:
        if e.msg == "Extra data":
            code, hint = "trailing_content", "Return exactly one complete JSON value; omit any trailing text."
        elif e.pos >= len(text.rstrip(" \n\t\r")) or e.msg.startswith("Unterminated string"):
            code, hint = "incomplete_or_invalid", "Request the complete response again; do not guess omitted data."
        else:
            code, hint = "invalid_json", "Correct JSON syntax at the reported location."
        raise Failure(code, hint, line=e.lineno, column=e.colno,
                      coordinates="unwrapped_json" if wrapped else "input") from None

    count = 0

    def walk(value, path):
        nonlocal count
        count += 1
        if count > MAX_NODES:
            raise Failure("node_limit", "Reduce the number of values.", maxNodes=MAX_NODES)
        if value is BAD_NUMBER:
            raise Failure("nonfinite_number", "JSON has no NaN or Infinity; request a source-backed value.",
                          **location(path, public))
        if isinstance(value, Pairs):
            result = {}
            for key, child in value:
                if any(0xD800 <= ord(c) <= 0xDFFF for c in key):
                    raise Failure("unpaired_surrogate", "Use valid Unicode scalar values.", **location(path, public))
                if key in result:
                    raise Failure("duplicate_key", "Resolve the repeated member from the source; do not keep the last value silently.",
                                  **location(path + [key], public))
                result[key] = walk(child, path + [key])
            return result
        if isinstance(value, list):
            return [walk(v, path + [i]) for i, v in enumerate(value)]
        if isinstance(value, str) and any(0xD800 <= ord(c) <= 0xDFFF for c in value):
            raise Failure("unpaired_surrogate", "Use valid Unicode scalar values.", **location(path, public))
        return value
    return walk(tree, []), wrapped


def read_bytes(name, limit):
    if name == "-":
        return sys.stdin.buffer.read(limit + 1)
    with open(name, "rb") as f:
        return f.read(limit + 1)


def schema_setup(raw):
    try:
        if version("jsonschema") != PIN:
            raise PackageNotFoundError
        from jsonschema import Draft202012Validator
        from jsonschema.exceptions import SchemaError
        from referencing import Registry
        from referencing.jsonschema import DRAFT202012
    except (ImportError, PackageNotFoundError):
        raise Failure("dependency", "Install the pinned requirements locally to enable schema validation.") from None
    schema, _ = decode(raw, set(), MAX_SCHEMA)
    try:
        Draft202012Validator.check_schema(schema)
    except (SchemaError, ValueError, TypeError):
        raise Failure("invalid_schema", "Correct the supplied Draft 2020-12 schema.") from None
    public = set()
    stack = [schema]
    while stack:
        node = stack.pop()
        if isinstance(node, bool):
            continue
        if node.get("$schema", DIALECT) != DIALECT:
            raise Failure("unsupported_dialect", "Supply a Draft 2020-12 schema.")
        if any(k in node for k in ("$id", "$dynamicRef", "$dynamicAnchor", "$vocabulary", "$recursiveRef")):
            raise Failure("schema_profile", "Use a standalone schema without resource IDs or dynamic references.")
        if "$ref" in node:
            ref = node["$ref"]
            if not re.fullmatch(r"#/\$defs/[A-Za-z0-9_.-]+", ref):
                raise Failure("reference_policy", "Bundle referenced schemas under the root $defs; use #/$defs/NAME only.")
            if not isinstance(schema, dict) or ref[8:] not in schema.get("$defs", {}):
                raise Failure("unresolved_ref", "Define each referenced name in the root $defs.")
        public.update(k for k in node.get("properties", {})
                      if len(k) <= 80 and all(c.isprintable() for c in k))
        public.update(k for k in node.get("required", [])
                      if len(k) <= 80 and all(c.isprintable() for c in k))
        stack.extend(DRAFT202012.subresources_of(node))
    return Draft202012Validator(schema, registry=Registry()), public


def report(status, error):
    result = dict(status=status, error=error)
    if status == "invalid":
        loc = error.get("pointer")
        # JSON-quote a schema-declared pointer; no raw values or arbitrary candidate keys.
        where = (" At JSON Pointer " + json.dumps(loc, ensure_ascii=True) + ".") if loc is not None else ""
        if error.get("pathRedacted"):
            where += " This is the nearest disclosable ancestor."
        if "missingPointer" in error:
            where += " Missing member: " + json.dumps(error["missingPointer"], ensure_ascii=True) + "."
        if "expectedType" in error:
            where += " Required type: " + json.dumps(error["expectedType"], ensure_ascii=True) + "."
        if "line" in error:
            where += f" At line {error['line']}, column {error['column']} ({error['coordinates']})."
        result["correctionPrompt"] = (
            "Using the original source and contract, return one complete JSON value only. "
            + error["hint"] + where +
            " Do not invent missing facts, guess between duplicates, or silently coerce types. "
            "If the source is insufficient, request clarification separately.")
    return result


def evaluate(raw, schema_raw=None, unwrap=False):
    public, validator = set(), None
    if schema_raw is not None:
        try:
            validator, public = schema_setup(schema_raw)
        except Failure as e:
            return report("not_checked", dict(document="schema", **e.report))
    try:
        value, wrapped = decode(raw, public, MAX_BYTES, unwrap)
    except Failure as e:
        limits = ("size_limit", "depth_limit", "node_limit", "number_limit")
        return report("not_checked" if e.report["code"] in limits else "invalid", e.report)
    if validator is not None:
        error = next(validator.iter_errors(value), None)
        if error is not None:
            keyword = error.validator
            hints = {"type": "Provide a source value of the required JSON type.",
                     "required": "Supply the missing required field from the source.",
                     "additionalProperties": "Remove unrequested fields only if the contract rules them out.",
                     "enum": "Use an allowed value supported by the source.",
                     "oneOf": "Ensure the value satisfies exactly one allowed alternative."}
            detail = dict(code="schema_mismatch", keyword=keyword,
                          hint=hints.get(keyword, "Check this value against the indicated schema constraint."),
                          **location(list(error.absolute_path), public))
            if keyword == "type":
                detail["expectedType"] = error.validator_value
            if keyword == "required":
                missing = next((k for k in error.validator_value if k not in error.instance), None)
                if missing is not None and missing in public and not detail["pathRedacted"]:
                    detail["missingPointer"] = ptr([*error.absolute_path, missing])
            return report("invalid", detail)
    return dict(status="valid", checked="syntax_and_schema" if validator is not None else "syntax_only",
                unwrappedFence=wrapped)


def worker(conn, raw, schema, unwrap):
    try:
        # Libraries may include a schema/payload or local paths in warnings.
        # Do not emit their raw diagnostics, or a second report on stderr.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            try:
                result = evaluate(raw, schema, unwrap)
            except Exception:
                result = report("not_checked", dict(code="evaluation_failed",
                                hint="Check for unsupported or cyclic schemas; no validity decision was made."))
        try:
            conn.send(result)
        except (OSError, EOFError):
            # The parent may have closed a timed-out worker's pipe. Its
            # timeout report is authoritative; don't leak a child traceback.
            pass
    finally:
        conn.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", help="UTF-8 JSON path, or - for stdin")
    p.add_argument("--schema", help="trusted local Draft 2020-12 schema")
    p.add_argument("--unwrap-fence", action="store_true", help="accept exactly one standalone JSON fence")
    args = p.parse_args()
    try:
        if args.schema == "-":
            raise ValueError
        raw = read_bytes(args.input, MAX_BYTES)
        schema = None if args.schema is None else read_bytes(args.schema, MAX_SCHEMA)
        ctx = get_context("spawn")
        receive, send = ctx.Pipe(duplex=False)
        proc = ctx.Process(target=worker, args=(send, raw, schema, args.unwrap_fence))
        proc.start()
        send.close()
        try:
            if receive.poll(TIMEOUT):
                try:
                    result = receive.recv()
                except EOFError:
                    result = report("not_checked", dict(code="worker_exit", hint="Worker exited without a result."))
            else:
                result = report("not_checked", dict(code="timeout", hint="Simplify inputs and schema before retrying."))
        finally:
            receive.close()
            proc.join(0.1)
            if proc.is_alive():
                proc.kill()
            proc.join()
    except (OSError, ValueError):
        result = report("not_checked", dict(code="input_error", hint="Provide a readable local file; only the candidate may use stdin."))
    print(json.dumps(result, ensure_ascii=True, separators=(",", ":")))
    return {"valid": 0, "invalid": 1, "not_checked": 2}[result["status"]]


if __name__ == "__main__":
    sys.exit(main())
