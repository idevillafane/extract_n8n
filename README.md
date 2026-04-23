# extract_n8n

A small utility to split an `n8n` workflow JSON into a local filesystem layout that is easier to read, edit, diff, and share.

The goal is practical:

- make workflows pleasant to work with in VS Code
- separate embedded code and prompts from the main workflow JSON
- reduce noisy context for LLMs
- keep the transformation reversible

## What It Does

`extract_n8n.py` converts a workflow JSON into a compact project-like directory:

- `workflow.yaml`
  Main manifest with workflow structure, node references, and connections.
- `.workflow.metadata.yaml`
  Secondary metadata such as positions and internal node identity data.
- `nodes/`
  One JSON file per node with the remaining scalar parameters.
- `code/`
  Extracted code blocks by language.
- `http/`
  One canonical request JSON per HTTP node.
- `prompts/`
  AI prompt text extracted as Markdown.
- `credentials/`
  Minimal credential references.
- `README.md`
  A generated per-workflow guide inside extracted outputs.

## Why This Layout

A raw `n8n` workflow JSON tends to mix together:

- control flow
- node configuration
- SQL
- JavaScript
- Python
- HTTP request payloads
- AI prompts
- editor metadata

That makes it harder to:

- inspect in an IDE
- review in git
- edit embedded code safely
- give only relevant context to an LLM

This tool separates those concerns while preserving round-trip reconstruction.

## Supported Extraction Rules

The current extractor pulls out the parts that are usually worth editing separately:

- SQL-like fields to `.sql`
- JavaScript code to `.js`
- Python code to `.py`
- AI prompt fields to `.md`
- structured internal logic such as `conditions`, `assignments`, and `rules` to `.n8n.json`
- HTTP request nodes into a single `http/<node>.request.n8n.json`
- workflow metadata into `.workflow.metadata.yaml`

Small scalar config stays inline in each node JSON.

## Reversibility

This design is intended to be reversible.

You can:

1. extract a workflow into files
2. edit the files locally
3. rebuild the workflow JSON

The reverse step restores:

- node parameters
- embedded code
- prompts
- HTTP requests
- credentials
- positions
- node ids when preserved in metadata

## Usage

### Forward

```bash
extract_n8n.py workflow.json my_workflow
```

Short form:

```bash
extract_n8n.py workflow my_workflow
```

Rules:

- if `source` has no path and no `.json`, `.json` is assumed
- if `tag` has no path, output is created in `./<tag>`

Examples:

```bash
extract_n8n.py lead_ingest.json lead_ingest
extract_n8n.py lead_ingest lead_ingest
extract_n8n.py /path/to/workflow.json extracted/workflow_a
```

### Reverse

```bash
extract_n8n.py --reverse my_workflow rebuilt.json
```

Alias:

```bash
extract_n8n.py -r my_workflow rebuilt
```

Rules:

- if reverse output has no `.json`, `.json` is added
- if reverse output has no path, output is written to `./<name>.json`

Examples:

```bash
extract_n8n.py -r lead_ingest rebuilt_lead_ingest
extract_n8n.py --reverse extracted/workflow_a rebuilt.json
```

## Example Output Tree

```text
my_workflow/
├── .workflow.metadata.yaml
├── README.md
├── credentials/
│   └── postgres__123.json
├── code/
│   ├── js/
│   │   └── Transform.js
│   ├── n8n/
│   │   ├── If_Check.conditions.n8n.json
│   │   └── Set_Fields.assignments.n8n.json
│   └── sql/
│       └── Run_SQL.sql
├── http/
│   └── Call_API.request.n8n.json
├── nodes/
│   ├── Call_API.json
│   ├── If_Check.json
│   ├── Run_SQL.json
│   └── Transform.json
├── prompts/
│   └── AI_Agent.systemMessage.md
└── workflow.yaml
```

## AI Nodes

For AI-oriented nodes, prompt-like fields with real content are extracted as Markdown so they can be edited as documents instead of being buried in JSON.

Typical examples:

- `systemMessage`
- `systemPrompt`
- `prompt`
- `text`

This keeps agent instructions easy to review and cheap to provide to an LLM.

## HTTP Nodes

HTTP request nodes are grouped into a single request file instead of splitting headers, query params, and body into many separate files.

That keeps the result easier to reason about and edit.

## Name Collisions

If two nodes sanitize to the same filesystem-friendly name, the extractor keeps names readable and makes them unique with a stable suffix.

Example:

- `AI Agent` -> `AI_Agent`
- second `AI Agent` -> `AI_Agent__def_999`

This avoids file collisions while preserving a human-friendly layout.

## Intended Workflow

A practical workflow looks like this:

1. export a workflow from `n8n`
2. run `extract_n8n.py`
3. edit SQL, JS, Python, prompts, and node config in your IDE
4. review changes in git
5. rebuild the workflow JSON when needed

## Philosophy

This is not trying to invent a new workflow standard.

It is a local, pragmatic representation optimized for:

- human editing
- source control
- IDE navigation
- LLM-assisted work with lower context noise

## Script

The main script is expected to be used as:

```bash
~/.local/nacho_scripts/extract_n8n.py
```

You can also create your own alias, for example:

```bash
alias n8x='~/.local/nacho_scripts/extract_n8n.py'
```

Then:

```bash
n8x workflow my_workflow
n8x -r my_workflow rebuilt
```

## Status

Current design goals implemented:

- reversible forward/reverse flow
- compact filesystem layout
- hidden workflow metadata file
- code extraction by language
- prompt extraction for AI nodes
- grouped HTTP request extraction
- collision-safe node filenames

## License

Add the license you want before publishing.
