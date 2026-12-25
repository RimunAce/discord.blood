#!/usr/bin/env python3
"""Generate `discord/routes_generated.blood` from `specs/discord-openapi.json`.

Usage (from the workspace root):
    python tools/gen_routes.py            # write discord/routes_generated.blood
    python tools/gen_routes.py --check    # exit non-zero if the file is stale

Standard library only. Output is deterministic: same spec in, same bytes out.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SPEC_REL = "specs/discord-openapi.json"
OUT_REL = "discord/routes_generated.blood"
REST_REL = "discord/rest.blood"
GENERATION_COMMAND = "python tools/gen_routes.py"

HTTP_METHODS = ("get", "put", "post", "delete", "patch", "options", "head", "trace")
METHOD_ENUM = {
    "get": "Get",
    "put": "Put",
    "post": "Post",
    "delete": "Delete",
    "patch": "Patch",
    "options": "Options",
    "head": "Head",
    "trace": "Trace",
}
PATH_ITEM_KEYS = {"parameters", "summary", "description", "servers", "$ref"} | set(HTTP_METHODS)

# Existing public/private RestClient methods in rest.blood. Kept hardcoded so the
# generator still refuses collisions even if rest.blood cannot be scanned.
RESERVED_RESTCLIENT_METHODS = {
    "new",
    "bearer",
    "public",
    "with_base",
    "with_user_agent",
    "with_max_retries",
    "base",
    "auth",
    "max_retries",
    "request",
    "request_with",
    "request_public",
    "request_auto",
    "request_body",
    "request_raw",
    "request_binary",
    "request_multipart",
    "request_multipart_public",
    "rest_response",
    "is_success",
    "json",
    "value",
    "with_data",
    "with_type",
    "with_description",
}

# Words that cannot be used as ordinary bindings in Blood.
BLOOD_KEYWORDS = {
    "as",
    "break",
    "catch",
    "const",
    "continue",
    "defer",
    "else",
    "enum",
    "fail",
    "fails",
    "false",
    "fn",
    "for",
    "from",
    "if",
    "impl",
    "in",
    "is",
    "let",
    "linear",
    "loop",
    "match",
    "mod",
    "move",
    "mut",
    "namespace",
    "needs",
    "not",
    "or",
    "and",
    "priv",
    "pub",
    "ref",
    "requires",
    "return",
    "self",
    "Self",
    "static",
    "struct",
    "test",
    "trait",
    "true",
    "try",
    "use",
    "view",
    "where",
    "while",
    "yield",
}

IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
PLACEHOLDER_RE = re.compile(r"\{([^{}]*)\}")

# Local names used inside every generated function; a spec parameter with one
# of these names would shadow or collide with them, so reject it.
RESERVED_LOCALS = {"c", "req_path", "query_pairs", "body", "audit_log_reason"}


class SpecError(Exception):
    """Raised when the OpenAPI snapshot cannot be mapped safely to Blood."""


@dataclass
class QueryParam:
    wire_name: str
    arg_name: str
    kind: str  # str | i64 | f64 | bool | vec_str | vec_i64
    required: bool


@dataclass
class PathParam:
    wire_name: str
    arg_name: str


@dataclass
class BodyInfo:
    present: bool = False
    required: bool = False
    mode: str = "none"  # none | json | multipart_payload
    has_json: bool = False
    has_multipart: bool = False
    has_form: bool = False


@dataclass
class SecurityInfo:
    label: str  # auth | optional auth | public
    call: str  # request | request_auto | request_public


@dataclass
class Operation:
    path: str
    method: str
    operation_id: str
    doc_lines: list[str]
    path_params: list[PathParam]
    required_query: list[QueryParam]
    optional_query: list[QueryParam]
    body: BodyInfo
    security: SecurityInfo
    summary: str = ""
    source_order: int = 0
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class GeneratedStats:
    path_count: int = 0
    operation_count: int = 0
    function_count: int = 0
    auth_count: int = 0
    optional_auth_count: int = 0
    public_count: int = 0
    query_count: int = 0
    required_query_count: int = 0
    optional_query_count: int = 0
    body_count: int = 0
    json_body_count: int = 0
    multipart_only_count: int = 0
    multipart_capable_count: int = 0
    query_kinds: dict[str, int] = field(default_factory=dict)


def deref(spec: dict[str, Any], node: Any, *, where: str = "schema") -> Any:
    """Resolve a local JSON Pointer `$ref` chain; reject external/malformed refs."""
    seen: set[str] = set()
    while isinstance(node, dict) and "$ref" in node:
        ref = node["$ref"]
        if not isinstance(ref, str) or not ref.startswith("#/"):
            raise SpecError(f"{where}: unsupported $ref {ref!r}")
        if ref in seen:
            raise SpecError(f"{where}: cyclic $ref {ref!r}")
        seen.add(ref)
        cur: Any = spec
        for raw_part in ref[2:].split("/"):
            part = raw_part.replace("~1", "/").replace("~0", "~")
            if not isinstance(cur, dict) or part not in cur:
                raise SpecError(f"{where}: unresolved $ref {ref!r}")
            cur = cur[part]
        node = cur
    return node


def value_kind(value: Any) -> str:
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "i64"
    if isinstance(value, float):
        return "f64"
    if isinstance(value, str):
        return "str"
    if value is None:
        return "null"
    return "unknown"


def combine_kinds(kinds: list[str]) -> str:
    non_null = [k for k in kinds if k != "null"]
    if not non_null:
        return "null"
    unique = set(non_null)
    if len(unique) == 1:
        return non_null[0]
    return "unknown"


def schema_kind(spec: dict[str, Any], schema: Any, *, where: str) -> str:
    """Classify a schema as str | i64 | f64 | bool | vec_str | vec_i64 | null | unknown."""
    if schema is None:
        return "unknown"
    schema = deref(spec, schema, where=where)
    if not isinstance(schema, dict):
        return "unknown"
    raw_type = schema.get("type")
    if isinstance(raw_type, list):
        non_null = [t for t in raw_type if t != "null"]
        raw_type = non_null[0] if len(non_null) == 1 else None
    if raw_type == "string":
        return "str"
    if raw_type == "integer":
        return "i64"
    if raw_type == "number":
        return "f64"
    if raw_type == "boolean":
        return "bool"
    if raw_type == "null":
        return "null"
    if raw_type == "array":
        item_kind = schema_kind(spec, schema.get("items"), where=f"{where}[]")
        return "vec_i64" if item_kind == "i64" else "vec_str"
    if raw_type == "object":
        return "unknown"
    if "allOf" in schema:
        branches = schema["allOf"]
        if not isinstance(branches, list) or not branches:
            return "unknown"
        return combine_kinds(
            [schema_kind(spec, b, where=f"{where}.allOf[{i}]") for i, b in enumerate(branches)]
        )
    if "oneOf" in schema or "anyOf" in schema:
        key = "oneOf" if "oneOf" in schema else "anyOf"
        branches = schema[key]
        if not isinstance(branches, list) or not branches:
            return "unknown"
        return combine_kinds(
            [schema_kind(spec, b, where=f"{where}.{key}[{i}]") for i, b in enumerate(branches)]
        )
    if "const" in schema:
        return value_kind(schema["const"])
    if "enum" in schema and isinstance(schema["enum"], list) and schema["enum"]:
        return combine_kinds([value_kind(v) for v in schema["enum"]])
    return "unknown"


def query_kind(spec: dict[str, Any], schema: Any, *, where: str) -> str:
    kind = schema_kind(spec, schema, where=where)
    if kind in ("str", "i64", "f64", "bool", "vec_str", "vec_i64"):
        return kind
    # Unknown unions (and nullable/untyped schema shapes) travel as strings.
    return "str"


def blood_string_literal(text: str) -> str:
    """Encode a plain Blood string literal (no interpolation)."""
    out: list[str] = []
    for ch in text:
        code = ord(ch)
        if code < 0x20 or code == 0x7F:
            raise SpecError(f"control character U+{code:04X} in generated string literal")
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "$":
            out.append("$$")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def validate_identifier(name: Any, what: str) -> str:
    if not isinstance(name, str) or not IDENT_RE.match(name) or name in BLOOD_KEYWORDS:
        raise SpecError(f"{what}: invalid Blood identifier {name!r}")
    return name


def sanitize_param_name(name: str, used: set[str], what: str) -> str:
    if not isinstance(name, str) or not name or not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", name):
        raise SpecError(f"{what}: parameter name {name!r} is not a valid Blood identifier")
    candidate = name
    if candidate in BLOOD_KEYWORDS or candidate in RESERVED_LOCALS:
        candidate = f"{name}_"
    while candidate in used:
        candidate = f"{candidate}_"
    if not IDENT_RE.match(candidate) or candidate in BLOOD_KEYWORDS:
        raise SpecError(f"{what}: cannot derive a safe argument name from {name!r}")
    return candidate


def path_template_parts(path: str) -> list[tuple[str, str]]:
    """Split `/a/{x}/b` into [('lit', '/a/'), ('var', 'x'), ('lit', '/b')]."""
    if not isinstance(path, str) or not path.startswith("/"):
        raise SpecError(f"path {path!r} must start with '/'")
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in path):
        raise SpecError(f"path {path!r} contains a control character")
    parts: list[tuple[str, str]] = []
    pos = 0
    for match in PLACEHOLDER_RE.finditer(path):
        literal = path[pos : match.start()]
        if "{" in literal or "}" in literal:
            raise SpecError(f"path {path!r} has an unbalanced brace")
        if literal:
            parts.append(("lit", literal))
        name = match.group(1)
        if not IDENT_RE.match(name):
            raise SpecError(f"path {path!r} has invalid placeholder {{{name}}}")
        parts.append(("var", name))
        pos = match.end()
    tail = path[pos:]
    if "{" in tail or "}" in tail:
        raise SpecError(f"path {path!r} has an unbalanced brace")
    if tail:
        parts.append(("lit", tail))
    return parts


def write_path_interpolation(parts: list[tuple[str, str]], arg_names: dict[str, str]) -> str:
    """Return the contents (no surrounding quotes) of a path literal with `${arg}` holes."""
    out: list[str] = []
    for kind, value in parts:
        if kind == "lit":
            for ch in value:
                if ch == "\\":
                    out.append("\\\\")
                elif ch == '"':
                    out.append('\\"')
                elif ch == "$":
                    out.append("$$")
                else:
                    out.append(ch)
        else:
            if value not in arg_names:
                raise SpecError(f"path placeholder {{{value}}} has no matching path parameter")
            out.append("${" + arg_names[value] + "}")
    return "".join(out)


def scan_existing_restclient_methods(rest_path: Path) -> set[str]:
    names: set[str] = set()
    if not rest_path.is_file():
        return names
    text = rest_path.read_text(encoding="utf-8")
    for match in re.finditer(r"^\s*(?:pub\s+|priv\s+)?fn\s+RestClient\.([A-Za-z_][A-Za-z0-9_]*)", text, re.M):
        names.add(match.group(1))
    return names


def classify_security(spec: dict[str, Any], op: dict[str, Any], where: str) -> SecurityInfo:
    if "security" in op:
        security = op["security"]
    else:
        security = spec.get("security")
    if security is None:
        return SecurityInfo("public", "request_public")
    if not isinstance(security, list):
        raise SpecError(f"{where}: security must be a list")
    if len(security) == 0:
        return SecurityInfo("public", "request_public")
    schemes = set(spec.get("components", {}).get("securitySchemes", {}).keys())
    empty_present = False
    auth_present = False
    for i, requirement in enumerate(security):
        if not isinstance(requirement, dict):
            raise SpecError(f"{where}: security[{i}] must be an object")
        if len(requirement) == 0:
            empty_present = True
            continue
        for scheme in requirement.keys():
            if schemes and scheme not in schemes:
                raise SpecError(f"{where}: security references unknown scheme {scheme!r}")
        auth_present = True
    if empty_present and auth_present:
        return SecurityInfo("optional auth", "request_auto")
    if empty_present:
        return SecurityInfo("public", "request_public")
    if auth_present:
        return SecurityInfo("auth", "request")
    return SecurityInfo("public", "request_public")


def merge_parameters(spec: dict[str, Any], item: dict[str, Any], op: dict[str, Any], where: str) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    index: dict[tuple[str, str], int] = {}
    for level, raw_list in (("path item", item.get("parameters", [])), ("operation", op.get("parameters", []))):
        if raw_list is None:
            raw_list = []
        if not isinstance(raw_list, list):
            raise SpecError(f"{where}: {level} parameters must be a list")
        level_keys: set[tuple[str, str]] = set()
        for i, raw in enumerate(raw_list):
            prm = deref(spec, raw, where=f"{where}: {level} parameter[{i}]")
            if not isinstance(prm, dict):
                raise SpecError(f"{where}: {level} parameter[{i}] is not an object")
            name = prm.get("name")
            loc = prm.get("in")
            if not isinstance(name, str) or not name or any(ord(ch) < 0x20 for ch in name):
                raise SpecError(f"{where}: invalid parameter name {name!r}")
            if loc not in ("path", "query"):
                raise SpecError(f"{where}: unsupported parameter location {loc!r} for {name!r}")
            key = (name, loc)
            if key in level_keys:
                raise SpecError(f"{where}: duplicate {loc} parameter {name!r} at {level} level")
            level_keys.add(key)
            if key in index:
                merged[index[key]] = prm
            else:
                index[key] = len(merged)
                merged.append(prm)
    return merged


def analyze_body(spec: dict[str, Any], op: dict[str, Any], where: str) -> BodyInfo:
    if "requestBody" not in op:
        return BodyInfo()
    rb = deref(spec, op["requestBody"], where=f"{where}: requestBody")
    if not isinstance(rb, dict):
        raise SpecError(f"{where}: requestBody must be an object")
    content = rb.get("content")
    if not isinstance(content, dict) or not content:
        raise SpecError(f"{where}: requestBody.content is missing or empty")
    required = rb.get("required", False)
    if not isinstance(required, bool):
        raise SpecError(f"{where}: requestBody.required must be a boolean")
    has_json = "application/json" in content
    has_multipart = "multipart/form-data" in content
    has_form = "application/x-www-form-urlencoded" in content
    if has_json:
        media = deref(spec, content["application/json"], where=f"{where}: requestBody JSON media")
        if not isinstance(media, dict) or "schema" not in media:
            raise SpecError(f"{where}: application/json requestBody has no schema")
        mode = "json"
    elif has_multipart:
        media = deref(spec, content["multipart/form-data"], where=f"{where}: requestBody multipart media")
        if not isinstance(media, dict) or "schema" not in media:
            raise SpecError(f"{where}: multipart/form-data requestBody has no schema")
        mode = "multipart_payload"
    elif has_form:
        raise SpecError(f"{where}: form-urlencoded-only requestBody is not supported (no JSON or multipart media)")
    else:
        keys = ", ".join(sorted(content.keys()))
        raise SpecError(f"{where}: unsupported requestBody media types: {keys}")
    return BodyInfo(
        present=True,
        required=required,
        mode=mode,
        has_json=has_json,
        has_multipart=has_multipart,
        has_form=has_form,
    )


def clean_summary(op: dict[str, Any], limit: int = 96) -> str:
    raw = op.get("summary") or op.get("description") or ""
    if not isinstance(raw, str):
        return ""
    text = " ".join(raw.split())
    if not text:
        return ""
    # Keep the first sentence when the description has several.
    sentence_end = text.find(". ")
    if sentence_end != -1:
        text = text[: sentence_end + 1]
    if len(text) > limit:
        cut = text[: limit - 3].rstrip()
        text = cut + "..."
    return text


def build_operation(spec: dict[str, Any], path: str, method: str, item: dict[str, Any], op: dict[str, Any], order: int, used_ids: set[str], reserved_methods: set[str]) -> Operation:
    where = f"{method.upper()} {path}"
    if not isinstance(op, dict):
        raise SpecError(f"{where}: operation must be an object")
    op_id = op.get("operationId")
    if not isinstance(op_id, str) or not IDENT_RE.match(op_id) or op_id in BLOOD_KEYWORDS:
        raise SpecError(f"{where}: operationId {op_id!r} is not a valid Blood identifier")
    if op_id in used_ids:
        raise SpecError(f"{where}: duplicate operationId {op_id!r}")
    if op_id in reserved_methods:
        raise SpecError(f"{where}: operationId {op_id!r} collides with an existing RestClient method")
    used_ids.add(op_id)

    parts = path_template_parts(path)
    placeholders = [value for kind, value in parts if kind == "var"]
    if len(placeholders) != len(set(placeholders)):
        raise SpecError(f"{where}: duplicate path placeholder in template")

    params = merge_parameters(spec, item, op, where)
    used_arg_names = {"c", "body", "audit_log_reason"}
    path_params: list[PathParam] = []
    required_query: list[QueryParam] = []
    optional_query: list[QueryParam] = []
    path_param_names: set[str] = set()
    query_names: set[str] = set()

    for prm in params:
        wire = prm["name"]
        loc = prm["in"]
        if loc == "path":
            if prm.get("required") is False:
                raise SpecError(f"{where}: path parameter {wire!r} cannot be optional")
            arg = sanitize_param_name(wire, used_arg_names, f"{where} path param")
            used_arg_names.add(arg)
            if "schema" not in prm:
                raise SpecError(f"{where}: path parameter {wire!r} has no schema")
            path_params.append(PathParam(wire, arg))
            path_param_names.add(wire)
        else:
            if "schema" not in prm:
                raise SpecError(f"{where}: query parameter {wire!r} has no schema")
            arg = sanitize_param_name(wire, used_arg_names, f"{where} query param")
            used_arg_names.add(arg)
            kind = query_kind(spec, prm["schema"], where=f"{where} query {wire}")
            qp = QueryParam(wire, arg, kind, bool(prm.get("required", False)))
            if qp.required:
                required_query.append(qp)
            else:
                optional_query.append(qp)
            query_names.add(wire)

    missing = [p for p in placeholders if p not in path_param_names]
    extra = [p for p in path_param_names if p not in placeholders]
    if missing:
        raise SpecError(f"{where}: path template placeholders missing parameter definitions: {missing}")
    if extra:
        raise SpecError(f"{where}: path parameters not present in template: {extra}")
    if not path_params and placeholders:
        raise SpecError(f"{where}: path placeholders without parameters")

    # Verify arg names are unique across path + query (locals already reserved).
    all_args = [p.arg_name for p in path_params] + [q.arg_name for q in required_query] + [q.arg_name for q in optional_query]
    if len(all_args) != len(set(all_args)):
        raise SpecError(f"{where}: duplicate argument names derived: {all_args}")

    body = analyze_body(spec, op, where)
    security = classify_security(spec, op, where)
    summary = clean_summary(op)

    doc = [f"/// `{method.upper()} {path}` - {security.label}." + (f" {summary}" if summary else "")]
    if body.has_multipart:
        if body.mode == "multipart_payload":
            doc.append("/// Multipart only: `body` is the JSON `payload_json` part; use `request_multipart` / `request_multipart_public` for files.")
        else:
            doc.append("/// Multipart: also accepts `multipart/form-data`; use `request_multipart` / `request_multipart_public` for files.")

    return Operation(
        path=path,
        method=method,
        operation_id=op_id,
        doc_lines=doc,
        path_params=path_params,
        required_query=required_query,
        optional_query=optional_query,
        body=body,
        security=security,
        summary=summary,
        source_order=order,
    )


def param_type(kind: str) -> str:
    return {
        "str": "str",
        "i64": "i64",
        "f64": "f64",
        "bool": "bool",
        "vec_str": "Vec<str>",
        "vec_i64": "Vec<i64>",
    }[kind]


def query_append_lines(qp: QueryParam, indent: str) -> list[str]:
    key_lit = blood_string_literal(qp.wire_name)
    arg = qp.arg_name
    lines: list[str] = []
    if qp.required:
        if qp.kind == "str":
            lines.append(f'{indent}query_pairs.push(({key_lit}, {arg}.clone()))')
        elif qp.kind in ("i64", "f64", "bool"):
            lines.append(f'{indent}query_pairs.push(({key_lit}, "${{{arg}}}"))')
        elif qp.kind == "vec_str":
            lines.append(f"{indent}for i in 0..{arg}.len() {{")
            lines.append(f'{indent}    query_pairs.push(({key_lit}, {arg}[i].clone()))')
            lines.append(f"{indent}}}")
        elif qp.kind == "vec_i64":
            lines.append(f"{indent}for i in 0..{arg}.len() {{")
            lines.append(f'{indent}    query_pairs.push(({key_lit}, "${{{arg}[i]}}"))')
            lines.append(f"{indent}}}")
    else:
        if qp.kind == "str":
            lines.append(f"{indent}match {arg} {{")
            lines.append(f'{indent}    .Some(v) => query_pairs.push(({key_lit}, v.clone())),')
            lines.append(f"{indent}    .None => (),")
            lines.append(f"{indent}}}")
        elif qp.kind in ("i64", "f64", "bool"):
            lines.append(f"{indent}match {arg} {{")
            lines.append(f'{indent}    .Some(v) => query_pairs.push(({key_lit}, "${{v}}")),')
            lines.append(f"{indent}    .None => (),")
            lines.append(f"{indent}}}")
        elif qp.kind == "vec_str":
            lines.append(f"{indent}for i in 0..{arg}.len() {{")
            lines.append(f'{indent}    query_pairs.push(({key_lit}, {arg}[i].clone()))')
            lines.append(f"{indent}}}")
        elif qp.kind == "vec_i64":
            lines.append(f"{indent}for i in 0..{arg}.len() {{")
            lines.append(f'{indent}    query_pairs.push(({key_lit}, "${{{arg}[i]}}"))')
            lines.append(f"{indent}}}")
    return lines


def render_operation(op: Operation, parts: list[tuple[str, str]]) -> list[str]:
    lines: list[str] = []
    lines.extend(op.doc_lines)
    lines.append(f"pub fn RestClient.{op.operation_id}(")
    lines.append("    c: RestClient,")
    for p in op.path_params:
        lines.append(f"    {p.arg_name}: str,")
    for q in op.required_query:
        lines.append(f"    {q.arg_name}: {param_type(q.kind)},")
    if op.body.present and op.body.required:
        lines.append("    body: str,")
    for q in op.optional_query:
        if q.kind.startswith("vec_"):
            lines.append(f"    {q.arg_name}: {param_type(q.kind)} = [],")
        else:
            lines.append(f"    {q.arg_name}: Option<{param_type(q.kind)}> = Option.None,")
    if op.body.present and not op.body.required:
        lines.append("    body: Option<str> = Option.None,")
    lines.append('    audit_log_reason: str = "",')
    lines.append(") -> RestResponse needs { http.Client, std.tasks.Tasks } fails { DiscordError } {")

    path_inner = write_path_interpolation(parts, {p.wire_name: p.arg_name for p in op.path_params})
    all_query = op.required_query + op.optional_query
    if all_query:
        lines.append("    let query_pairs: Vec<(str, str)> = []")
        for q in all_query:
            lines.extend(query_append_lines(q, "    "))
        lines.append(f'    let req_path: str = "{path_inner}${{discord.rest.query_suffix(query_pairs)}}"')
    else:
        lines.append(f'    let req_path: str = "{path_inner}"')

    if op.body.present and op.body.required:
        body_expr = "Option.Some(body.clone())"
    elif op.body.present and not op.body.required:
        body_expr = "body"
    else:
        body_expr = "Option.None"

    method_enum = METHOD_ENUM[op.method]
    lines.append(f"    c.{op.security.call}(.{method_enum}, req_path, {body_expr}, audit_log_reason)?")
    lines.append("}")
    return lines


def generate(spec_path: Path, rest_path: Path) -> tuple[str, GeneratedStats]:
    try:
        raw = spec_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SpecError(f"cannot read {spec_path}: {exc}") from exc
    try:
        spec = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise SpecError(f"invalid JSON in {spec_path}: {exc}") from exc
    if not isinstance(spec, dict):
        raise SpecError("OpenAPI document must be an object")
    paths = spec.get("paths")
    if not isinstance(paths, dict) or not paths:
        raise SpecError("OpenAPI document has no paths object")
    info = spec.get("info", {})
    if not isinstance(info, dict):
        raise SpecError("OpenAPI info must be an object")
    title = str(info.get("title", "unknown title"))
    version = str(info.get("version", "unknown version"))
    openapi_version = str(spec.get("openapi", "unknown"))

    reserved_methods = set(RESERVED_RESTCLIENT_METHODS)
    reserved_methods |= scan_existing_restclient_methods(rest_path)

    operations: list[Operation] = []
    used_ids: set[str] = set()
    order = 0
    for path, item in paths.items():
        if not isinstance(item, dict):
            raise SpecError(f"path item {path!r} must be an object")
        unknown_keys = set(item.keys()) - PATH_ITEM_KEYS
        if unknown_keys:
            raise SpecError(f"path item {path!r} has unsupported keys: {sorted(unknown_keys)}")
        for method, op in item.items():
            if method not in HTTP_METHODS:
                continue
            operations.append(build_operation(spec, path, method, item, op, order, used_ids, reserved_methods))
            order += 1

    if not operations:
        raise SpecError("no HTTP operations found in spec")

    stats = GeneratedStats(
        path_count=len(paths),
        operation_count=len(operations),
        function_count=len(operations),
    )
    for op in operations:
        if op.security.label == "auth":
            stats.auth_count += 1
        elif op.security.label == "optional auth":
            stats.optional_auth_count += 1
        else:
            stats.public_count += 1
        q_count = len(op.required_query) + len(op.optional_query)
        stats.query_count += q_count
        stats.required_query_count += len(op.required_query)
        stats.optional_query_count += len(op.optional_query)
        for q in op.required_query + op.optional_query:
            stats.query_kinds[q.kind] = stats.query_kinds.get(q.kind, 0) + 1
        if op.body.present:
            stats.body_count += 1
            if op.body.mode == "json":
                stats.json_body_count += 1
            if op.body.mode == "multipart_payload":
                stats.multipart_only_count += 1
            if op.body.has_multipart:
                stats.multipart_capable_count += 1

    lines: list[str] = []
    lines.append("/// Discord REST route wrappers generated from `specs/discord-openapi.json`.")
    lines.append(f"/// Source: {title}, API version {version} (OpenAPI {openapi_version}), discord/discord-api-spec snapshot.")
    lines.append(f"/// Do not edit by hand. Regenerate with: {GENERATION_COMMAND}")
    lines.append(
        f"/// Coverage: {stats.path_count} paths, {stats.operation_count} operations, "
        f"{stats.function_count} generated `RestClient` methods "
        f"({stats.auth_count} auth, {stats.optional_auth_count} optional auth, {stats.public_count} public)."
    )
    lines.append(
        f"/// Bodies: {stats.body_count} operations with request bodies "
        f"({stats.json_body_count} JSON primary, {stats.multipart_only_count} multipart-only payload_json, "
        f"{stats.multipart_capable_count} multipart-capable); query parameters: {stats.query_count} "
        f"({stats.required_query_count} required, {stats.optional_query_count} optional)."
    )
    lines.append("namespace discord.rest")
    lines.append("")
    lines.append("/// Number of operations in the OpenAPI snapshot.")
    lines.append(f"pub const GENERATED_OPERATION_COUNT: u64 = {stats.operation_count}u64")
    lines.append("/// Number of paths in the OpenAPI snapshot.")
    lines.append(f"pub const GENERATED_PATH_COUNT: u64 = {stats.path_count}u64")
    lines.append("/// Number of generated `RestClient` methods.")
    lines.append(f"pub const GENERATED_FUNCTION_COUNT: u64 = {stats.function_count}u64")
    lines.append("/// Generated methods calling `request` (auth required).")
    lines.append(f"pub const GENERATED_AUTH_OPERATION_COUNT: u64 = {stats.auth_count}u64")
    lines.append("/// Generated methods calling `request_auto` (anonymous or authenticated).")
    lines.append(f"pub const GENERATED_OPTIONAL_AUTH_OPERATION_COUNT: u64 = {stats.optional_auth_count}u64")
    lines.append("/// Generated methods calling `request_public` (never sends Authorization).")
    lines.append(f"pub const GENERATED_PUBLIC_OPERATION_COUNT: u64 = {stats.public_count}u64")
    lines.append("")

    for op in operations:
        parts = path_template_parts(op.path)
        lines.extend(render_operation(op, parts))
        lines.append("")

    text = "\n".join(lines).rstrip("\n") + "\n"
    return text, stats


def summary_text(spec_path: Path, stats: GeneratedStats) -> str:
    kinds = ", ".join(f"{k}={v}" for k, v in sorted(stats.query_kinds.items()))
    return "\n".join(
        [
            f"spec: {spec_path}",
            f"paths: {stats.path_count}",
            f"operations: {stats.operation_count}",
            f"functions: {stats.function_count} (auth={stats.auth_count}, optional_auth={stats.optional_auth_count}, public={stats.public_count})",
            f"query parameters: {stats.query_count} (required={stats.required_query_count}, optional={stats.optional_query_count}; by type: {kinds or 'none'})",
            f"request bodies: {stats.body_count} (json_primary={stats.json_body_count}, multipart_only={stats.multipart_only_count}, multipart_capable={stats.multipart_capable_count})",
        ]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate Discord REST route wrappers from the OpenAPI snapshot.")
    parser.add_argument("--check", action="store_true", help="verify the generated file is up to date without writing it")
    parser.add_argument("--spec", default=SPEC_REL, help=f"spec path relative to workspace root (default: {SPEC_REL})")
    args = parser.parse_args(argv)

    spec_path = ROOT / args.spec
    out_path = ROOT / OUT_REL
    rest_path = ROOT / REST_REL

    try:
        text, stats = generate(spec_path, rest_path)
    except SpecError as exc:
        print(f"gen_routes: error: {exc}", file=sys.stderr)
        return 2

    print(summary_text(Path(args.spec), stats))
    encoded = text.encode("utf-8")

    if args.check:
        if not out_path.is_file():
            print(f"gen_routes: check failed: {OUT_REL} does not exist; run `{GENERATION_COMMAND}`", file=sys.stderr)
            return 1
        existing = out_path.read_bytes()
        if existing != encoded:
            print(f"gen_routes: check failed: {OUT_REL} is out of date; run `{GENERATION_COMMAND}`", file=sys.stderr)
            return 1
        print(f"check: {OUT_REL} is up to date ({len(encoded)} bytes)")
        return 0

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(encoded)
    print(f"wrote {OUT_REL} ({len(encoded)} bytes, {text.count(chr(10))} lines)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
