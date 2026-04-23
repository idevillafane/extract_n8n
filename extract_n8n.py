#!/usr/bin/env python3

import json
import os
import re
import sys
import yaml

EXTRACTED_TEXT_FIELDS = {
    "query": "sql",
    "sql": "sql",
    "jsCode": "js",
    "pythonCode": "py",
}

PROMPT_TEXT_FIELDS = {
    "prompt",
    "systemMessage",
    "systemPrompt",
    "text",
}

EXTRACTED_JSON_FIELDS = {
    "assignments",
    "conditions",
    "rules",
}

JSON_BLOB_MIN_CHARS = 300


# ---------- CLI

def die(msg):
    print(msg)
    sys.exit(1)


def script_name():
    return os.path.basename(sys.argv[0] or "extract_n8n.py")


def usage():
    name = script_name()
    return (
        f"Uso:\n"
        f"  {name} <input.json> <out_dir>\n"
        f"  {name} -r <dir> <out.json>\n"
        f"\n"
        f"Modo corto:\n"
        f"  {name} <source> <tag>\n"
        f"  {name} -r <source_dir> <tag>\n"
        f"\n"
        f"Reglas del modo corto:\n"
        f"  - si `source` no termina en `.json`, en forward se asume `.json`\n"
        f"  - si `tag` no incluye ruta, se usa `./<tag>`\n"
        f"  - en reverse, si `tag` no termina en `.json`, se agrega `.json`\n"
    )


def has_path(value):
    return os.path.dirname(value) != ""


def normalize_forward_input(path):
    if path.endswith(".json") or has_path(path):
        return path
    return f"{path}.json"


def normalize_forward_output(tag):
    if has_path(tag):
        return tag
    return os.path.join(".", tag)


def normalize_reverse_output(tag):
    target = tag
    if not target.endswith(".json"):
        target = f"{target}.json"
    if has_path(target):
        return target
    return os.path.join(".", target)


def parse_cli(raw_args):
    args = list(raw_args)
    if not args:
        die(usage())

    if args[0] in ("-h", "--help"):
        print(usage())
        sys.exit(0)

    reverse = False
    if args[0] in ("--reverse", "-r"):
        reverse = True
        args = args[1:]

    if len(args) != 2:
        die(usage())

    source, tag = args

    if reverse:
        return True, source, normalize_reverse_output(tag)

    return False, normalize_forward_input(source), normalize_forward_output(tag)


REVERSE, SRC_PATH, DST_PATH = parse_cli(sys.argv[1:])

if REVERSE:
    SRC_DIR, OUT_JSON = SRC_PATH, DST_PATH
else:
    INPUT_JSON, OUT_DIR = SRC_PATH, DST_PATH


# ---------- helpers

def sanitize(x: str) -> str:
    return re.sub(r"[^\w]+", "_", x).strip("_")


def short_token(value):
    token = sanitize(str(value))
    return token[:12] or "node"


def unique_node_id(node, index, used_ids):
    base = sanitize(node.get("name") or f"node_{index + 1}") or f"node_{index + 1}"
    node_ref = node.get("id")

    if base not in used_ids:
        used_ids.add(base)
        return base

    if node_ref:
        candidate = f"{base}__{short_token(node_ref)}"
        if candidate not in used_ids:
            used_ids.add(candidate)
            return candidate

    suffix = 2
    while True:
        candidate = f"{base}__{suffix}"
        if candidate not in used_ids:
            used_ids.add(candidate)
            return candidate
        suffix += 1


def ensure_dir(p):
    if p:
        os.makedirs(p, exist_ok=True)


def write_text(path, content):
    ensure_dir(os.path.dirname(path))
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


def write_json(path, obj):
    ensure_dir(os.path.dirname(path))
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)


def read_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def read_text(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def is_structured_value(value):
    return isinstance(value, (dict, list))


def blob_relpath(node_id, field, kind):
    if kind == "text":
        ext = EXTRACTED_TEXT_FIELDS[field]
        return f"code/{ext}/{node_id}.{ext}"
    if kind == "prompt":
        return f"prompts/{node_id}.{field}.md"
    return f"code/n8n/{node_id}.{field}.n8n.json"


def should_extract_json_field(field, value):
    if field in EXTRACTED_JSON_FIELDS:
        return True
    if not is_structured_value(value):
        return False
    if not value:
        return False
    return len(json.dumps(value, ensure_ascii=False, sort_keys=True)) >= JSON_BLOB_MIN_CHARS


def should_extract_prompt_field(node, field, value):
    if field not in PROMPT_TEXT_FIELDS:
        return False
    if not isinstance(value, str) or not value.strip():
        return False

    node_type = (node.get("type") or "").lower()
    ai_markers = ("langchain", "openai", "anthropic", "agent", "llm", "ai")
    return any(marker in node_type for marker in ai_markers)


def node_ref_key(node_entry):
    return node_entry.get("node_ref") or sanitize(node_entry.get("name") or "node")


def is_http_node(node, params):
    node_type = node.get("type") or ""
    return node_type == "n8n-nodes-base.httpRequest" or (
        "url" in params and "method" in params
    )


def extract_http_request(node_id, params, out_dir):
    http_fields = (
        "method",
        "url",
        "sendQuery",
        "queryParameters",
        "sendHeaders",
        "headers",
        "sendBody",
        "contentType",
        "specifyBody",
        "body",
    )

    request = {}
    for field in http_fields:
        if field in params:
            request[field] = params.pop(field)

    if not request:
        return None

    rel = f"http/{node_id}.request.n8n.json"
    write_json(os.path.join(out_dir, rel), request)
    return rel


def render_readme(workflow_name):
    title = workflow_name or "n8n workflow"
    return f"""# {title}

Este directorio fue generado por `extract_n8n.py`.

Objetivo:
- facilitar la navegacion del workflow dentro de un IDE
- separar codigo fuente editable del JSON original
- reducir el ruido estructural para lectura automatizada por un LLM

Estructura:
- `workflow.yaml`: manifiesto principal del workflow
- `.workflow.metadata.yaml`: metadata separada (por ejemplo posiciones)
- `nodes/`: un archivo JSON por nodo con parametros y referencias
- `code/`: bloques de codigo extraidos por lenguaje (`sql/`, `js/`, `py/`, `n8n/`)
- `http/`: una request canónica por nodo HTTP
- `prompts/`: prompts e instrucciones textuales de nodos IA
- `credentials/`: referencias minimas a credenciales usadas por nodos

Convenciones:
- Los campos de codigo como `query`, `jsCode` o `pythonCode` se extraen a archivos separados
- Los nodos HTTP se agrupan en una sola request JSON reversible
- Los nodos IA extraen prompts con contenido a archivos `.md`
- Los parametros estructurados pesados o de logica embebida se extraen a `*.n8n.json`
- El resto de los parametros escalares queda agrupado en un solo JSON por nodo
- `workflow.yaml` contiene conexiones y referencias; `.workflow.metadata.yaml` contiene metadata

Flujo recomendado:
1. editar codigo en `code/`
2. editar parametros estructurados en `nodes/`
3. reconstruir el workflow con `extract_n8n.py --reverse <dir> <out.json>`
"""


# ---------- FORWARD

def forward(input_json, out_dir):
    if not os.path.exists(input_json):
        die(f"No existe: {input_json}")

    ensure_dir(out_dir)
    nodes_dir = os.path.join(out_dir, "nodes")
    creds_dir = os.path.join(out_dir, "credentials")
    code_dir = os.path.join(out_dir, "code")
    http_dir = os.path.join(out_dir, "http")
    prompts_dir = os.path.join(out_dir, "prompts")
    ensure_dir(nodes_dir)
    ensure_dir(creds_dir)
    ensure_dir(code_dir)
    ensure_dir(http_dir)
    ensure_dir(prompts_dir)

    wf = read_json(input_json)

    out = {
        "workflow": wf.get("name"),
        "nodes": [],
        "connections": wf.get("connections") or {},
    }
    metadata = {
        "active": wf.get("active"),
        "settings": wf.get("settings"),
        "nodes": {},
    }

    write_text(os.path.join(out_dir, "README.md"), render_readme(wf.get("name")))

    cred_written = set()
    used_node_ids = set()

    for index, n in enumerate(wf.get("nodes", [])):
        node_name = n.get("name")
        node_id = unique_node_id(n, index, used_node_ids)

        entry = {
            "name": node_name,
            "type": n.get("type"),
            "typeVersion": n.get("typeVersion"),
            "node_ref": node_id,
        }
        metadata["nodes"][node_id] = {
            "original_id": n.get("id"),
            "original_name": node_name,
            "position": n.get("position"),
        }

        # ---- credentials
        creds = n.get("credentials") or {}
        cred_refs = {}
        for ctype, cval in creds.items():
            cid = cval.get("id")
            cname = cval.get("name")

            key = f"{sanitize(ctype)}__{sanitize(str(cid) if cid else cname)}"
            rel = f"credentials/{key}.json"
            full = os.path.join(out_dir, rel)

            if key not in cred_written:
                write_json(full, {
                    "type": ctype,
                    "id": cid,
                    "name": cname
                })
                cred_written.add(key)

            cred_refs[ctype] = rel

        if cred_refs:
            entry["credentials"] = cred_refs

        # ---- parameters
        params = dict(n.get("parameters") or {})
        blobs = {}
        http_request_rel = None

        if is_http_node(n, params):
            http_request_rel = extract_http_request(node_id, params, out_dir)

        for field in list(params.keys()):
            if field in EXTRACTED_TEXT_FIELDS and isinstance(params.get(field), str):
                rel = blob_relpath(node_id, field, "text")
                write_text(os.path.join(out_dir, rel), params.pop(field))
                blobs[field] = rel
            elif should_extract_prompt_field(n, field, params.get(field)):
                rel = blob_relpath(node_id, field, "prompt")
                write_text(os.path.join(out_dir, rel), params.pop(field))
                blobs[field] = rel

        for field in list(params.keys()):
            if should_extract_json_field(field, params[field]):
                rel = blob_relpath(node_id, field, "json")
                write_json(os.path.join(out_dir, rel), params.pop(field))
                blobs[field] = rel

        if blobs:
            entry["blobs"] = blobs
        if http_request_rel:
            entry["http_request_file"] = http_request_rel

        # parameters restantes
        if params:
            params_rel = f"nodes/{node_id}.json"
            write_json(os.path.join(out_dir, params_rel), params)
            entry["parameters_file"] = params_rel

        out["nodes"].append(entry)

    # YAML
    with open(os.path.join(out_dir, "workflow.yaml"), "w", encoding="utf-8") as f:
        yaml.dump(out, f, sort_keys=False, allow_unicode=True)
    with open(os.path.join(out_dir, ".workflow.metadata.yaml"), "w", encoding="utf-8") as f:
        yaml.dump(metadata, f, sort_keys=False, allow_unicode=True)

    print(f"✔ forward OK → {out_dir}")


# ---------- REVERSE

def reverse(src_dir, out_json):
    data = yaml.safe_load(open(os.path.join(src_dir, "workflow.yaml")))
    metadata_path = os.path.join(src_dir, ".workflow.metadata.yaml")
    metadata = yaml.safe_load(open(metadata_path)) if os.path.exists(metadata_path) else {}
    node_metadata = metadata.get("nodes") or {}

    nodes = []

    for n in data["nodes"]:
        params_file = n.get("parameters_file")
        params = read_json(os.path.join(src_dir, params_file)) if params_file else {}

        http_request_file = n.get("http_request_file")
        if http_request_file:
            params.update(read_json(os.path.join(src_dir, http_request_file)))

        for k, rel in (n.get("blobs") or {}).items():
            full = os.path.join(src_dir, rel)

            if rel.endswith(".json"):
                params[k] = read_json(full)
            else:
                params[k] = read_text(full)

        # credentials
        creds = {}
        for ctype, rel in (n.get("credentials") or {}).items():
            c = read_json(os.path.join(src_dir, rel))
            creds[ctype] = {
                "id": c.get("id"),
                "name": c.get("name"),
            }

        node = {
            "name": n["name"],
            "type": n["type"],
            "typeVersion": n.get("typeVersion"),
            "id": (node_metadata.get(node_ref_key(n)) or {}).get("original_id"),
            "position": (node_metadata.get(node_ref_key(n)) or {}).get("position"),
            "parameters": params,
        }

        if creds:
            node["credentials"] = creds

        nodes.append(node)

    wf = {
        "name": data["workflow"],
        "nodes": nodes,
        "connections": data.get("connections") or {},
        "active": metadata.get("active"),
        "settings": metadata.get("settings"),
    }

    write_json(out_json, wf)
    print(f"✔ reverse OK → {out_json}")


# ---------- RUN

if REVERSE:
    reverse(SRC_DIR, OUT_JSON)
else:
    forward(INPUT_JSON, OUT_DIR)
