"""Pure handoff preparation plus provider orchestration. No node/state persistence."""

import base64
import copy
import json
import mimetypes
import re

from . import client, prompts
from .contract import SCHEMA, ContractError, validate_document
from .router import model_for

MAX_MARKDOWN_BYTES = 2_000_000
CHUNK_CHARS = 8000
MAX_CHUNKS = 100
MAX_ASSETS = 100


def scoped_key(key, class_id):
    prefix = f"classes/{class_id}/"
    if not isinstance(key, str) or not key.startswith(prefix) or any(p in {".", ".."} for p in key.split("/")):
        raise ContractError("Storage reference is outside the source class")
    return key


def asset_manifest(assets, class_id):
    if not isinstance(assets, list) or len(assets) > MAX_ASSETS:
        raise ContractError("Invalid asset list or too many assets")
    manifest = {}
    for i, asset in enumerate(assets, 1):
        if not isinstance(asset, dict):
            raise ContractError("Invalid asset entry")
        key = scoped_key(asset.get("key"), class_id)
        kind = asset.get("kind", "image")
        if kind not in {"image", "graph", "equation"}:
            raise ContractError("Unsupported asset kind; audio/video processing is not implemented")
        ref = {"page": asset.get("page"), "asset_id": f"a{i}", "box": asset.get("box")}
        probe = {"schema_version": "0.1-proposal", "nodes": [{
            "id": "n1", "order": 0, "kind": "image", "confidence": 0,
            "source_ref": ref, "content": "validation", "extra": {"long_description": "validation"},
        }]}
        validate_document(probe, assets={f"a{i}": {}})
        manifest[f"a{i}"] = {"key": key, "kind": kind, "source_ref": ref}
    return manifest


def renumber(data):
    """Give the model's nodes ids n1..nK and orders 0..K-1 (final ids are reassigned later anyway)."""
    nodes = data.get("nodes") if isinstance(data, dict) else None
    if isinstance(nodes, list):
        for i, node in enumerate(nodes):
            if isinstance(node, dict):
                node["id"], node["order"] = f"n{i + 1}", i
    return data


def split_for_retry(text):
    """Split a chunk near its middle at a paragraph (or line) break, for a shorter retry."""
    middle = len(text) // 2
    for sep in ("\n\n", "\n", " "):
        cut = text.rfind(sep, 0, middle + 1)
        if cut <= 0:
            cut = text.find(sep, middle)
        if cut > 0:
            return text[:cut], text[cut:]
    return text[:middle], text[middle:]


# A cut-off reply ("incomplete_generation") is retried on halves of the chunk this many times deep.
MAX_SPLIT_DEPTH = 3
MIN_SPLIT_CHARS = 400


def repair_tables(data):
    """
    Make the model's tables well-formed instead of failing the whole document.

    Models often return a header-less table, a blank header cell, or ragged rows
    (common with slide decks). The contract rightly rejects those, but one bad table
    used to sink every page of the upload. Repairs, in place:
    - no headers: promote the first row to headers;
    - blank header cells: name them "Column N";
    - short rows: pad with empty cells (long rows widen the headers);
    - nothing tabular left: keep the content as a plain text node.
    Anything that isn't a dict-shaped table is left alone for validate_document to judge.
    """
    nodes = data.get("nodes") if isinstance(data, dict) else None
    if not isinstance(nodes, list):
        return data
    for node in nodes:
        if not isinstance(node, dict) or node.get("kind") != "table" or not isinstance(node.get("extra"), dict):
            continue
        extra = node["extra"]
        headers, rows = extra.get("headers"), extra.get("rows")
        if not isinstance(headers, list) or not isinstance(rows, list) or not all(isinstance(r, list) for r in rows):
            continue
        headers = [h if isinstance(h, str) else str(h) for h in headers]
        rows = [[c if isinstance(c, str) else str(c) for c in r] for r in rows if r]
        if not any(h.strip() for h in headers) and rows:
            headers, rows = rows[0], rows[1:]
        width = max([len(headers)] + [len(r) for r in rows])
        if width == 0:
            node["kind"], node["extra"] = "text", {"heading_level": None}
            continue
        headers = headers + [""] * (width - len(headers))
        extra["headers"] = [h.strip() or f"Column {i + 1}" for i, h in enumerate(headers)]
        extra["rows"] = [r + [""] * (width - len(r)) for r in rows]
    return data


def chunks(raw):
    if len(raw) > MAX_MARKDOWN_BYTES:
        raise ContractError("Markdown exceeds processing size limit")
    try:
        text = raw.decode("utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig")
    except UnicodeError:
        raise ContractError("Markdown must be UTF-8 or BOM-marked UTF-16") from None
    # Preserve slide markers; never infer PDF pages from form-feed-free text.
    parts = re.split(r"<!--\s*(?:Slide number|Page(?: number)?):\s*(\d+)\s*-->", text, flags=re.I)
    sections = [(None, parts[0])]
    sections.extend((int(parts[i]), parts[i + 1]) for i in range(1, len(parts), 2))
    result = []
    for page, section in sections:
        while section.strip():
            if len(section) <= CHUNK_CHARS:
                result.append((page, section))
                break
            cut = section.rfind("\n\n", 0, CHUNK_CHARS)
            if cut < CHUNK_CHARS // 2:
                cut = section.rfind("\n", 0, CHUNK_CHARS)
            if cut < CHUNK_CHARS // 2:
                cut = CHUNK_CHARS
            result.append((page, section[:cut]))
            section = section[cut:]
        if len(result) > MAX_CHUNKS:
            raise ContractError("Document has too many chunks")
    return result


def output_schema(kinds):
    schema = copy.deepcopy(SCHEMA)
    schema.pop("$schema", None)
    schema.pop("$id", None)
    branches = schema["properties"]["nodes"]["items"]["oneOf"]
    schema["properties"]["nodes"]["items"]["oneOf"] = [
        b for b in branches if b["properties"]["kind"]["const"] in kinds
    ]
    schema["properties"]["nodes"]["minItems"] = 1
    return schema


def image_block(data, key):
    mime = mimetypes.guess_type(key)[0]
    if mime not in {"image/png", "image/jpeg", "image/webp", "image/gif"}:
        raise ContractError("Provider image must be PNG, JPEG, WebP or GIF")
    if not data or len(data) > 8_000_000:
        raise ContractError("Image is empty or exceeds processing size limit")
    return {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{base64.b64encode(data).decode()}"}}


def _messages(instruction, data, image=None):
    content = [{"type": "text", "text": instruction + json.dumps(data, ensure_ascii=False)}]
    if image:
        content.append(image)
    return [{"role": "system", "content": prompts.SYSTEM}, {"role": "user", "content": content}]


def draft_document(*, raw, manifest, context, load_asset, accounting, heartbeat=lambda: None):
    records = []

    def draft_text(page, text, depth=0):
        heartbeat()
        try:
            result = client.complete(
                model=model_for("text"), messages=_messages(prompts.TEXT, {
                    "lecture_context": context, "page": page, "markdown": text,
                }), schema=output_schema({"text", "code", "equation", "table"}),
                purpose="process", prompt_version=prompts.PROCESS_VERSION, **accounting,
            )
        except client.ProviderError as exc:
            # The reply ran out of room (long tables, reasoning models): retry on halves.
            if str(exc) != "incomplete_generation" or depth >= MAX_SPLIT_DEPTH or len(text) < MIN_SPLIT_CHARS:
                raise
            for half in split_for_retry(text):
                if half.strip():
                    draft_text(page, half, depth + 1)
            return
        renumber(result.data)
        repair_tables(result.data)
        validate_document(result.data, assets={})
        for node in result.data["nodes"]:
            # Page provenance is supplied by the adapter, not guessed by the model.
            node["source_ref"] = {"page": page, "asset_id": None, "box": None}
            records.append((node, result.model))

    for page, text in chunks(raw):
        draft_text(page, text)
    for asset in manifest.values():
        heartbeat()
        result = client.complete(
            model=model_for("image"), messages=_messages(prompts.VISION, {
                "lecture_context": context, "source_ref": asset["source_ref"],
            }, image_block(load_asset(asset["key"]), asset["key"])),
            schema=output_schema({"image", "graph", "equation"}), purpose="describe_image",
            prompt_version=prompts.PROCESS_VERSION, **accounting,
        )
        renumber(result.data)
        validate_document(result.data, assets=manifest)
        if len(result.data["nodes"]) != 1:
            raise ContractError("An asset must produce exactly one node")
        node = result.data["nodes"][0]
        node["source_ref"] = dict(asset["source_ref"])
        records.append((node, result.model))
    if not records:
        raise ContractError("Document produced no reviewable content")
    # Sort by page only when all pages are known; otherwise retain insertion order.
    # This is an explicit fallback, not a claim to recover layout that B did not supply.
    if all(n["source_ref"]["page"] is not None for n, _ in records):
        records.sort(key=lambda r: r[0]["source_ref"]["page"])
    for i, (node, _) in enumerate(records):
        node.update(id=f"n{i + 1}", order=i)
    document = {"schema_version": "0.1-proposal", "nodes": [n for n, _ in records]}
    validate_document(document, assets=manifest)
    heartbeat()
    return document, [model for _, model in records]


def draft_revision(*, node, comment, context, manifest, load_asset, accounting):
    image = None
    asset_id = node["source_ref"]["asset_id"]
    if asset_id:
        asset = manifest[asset_id]
        image = image_block(load_asset(asset["key"]), asset["key"])
    result = client.complete(
        model=model_for("image" if image else "text"),
        messages=_messages(prompts.REVISION, {"node": node, "comment": comment, "lecture_context": context}, image),
        schema=output_schema({node["kind"]}), purpose="revise", prompt_version=prompts.REVISION_VERSION, **accounting,
    )
    renumber(result.data)
    repair_tables(result.data)
    validate_document(result.data, assets=manifest)
    if len(result.data["nodes"]) != 1:
        raise ContractError("Revision must produce one node")
    revised = result.data["nodes"][0]
    if revised["kind"] != node["kind"] or revised["source_ref"] != node["source_ref"]:
        raise ContractError("Revision changed node identity or provenance")
    return revised, result.model
