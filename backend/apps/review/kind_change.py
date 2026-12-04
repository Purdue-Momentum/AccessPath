"""Per-kind field validation for a node kind change.

The rules here MIRROR the per-kind contract in apps/pipeline/contract.py
(validate_document, roughly lines 107-131) and apps/pipeline/schema/nodes.schema.json
(the per-kind `oneOf` branches with `additionalProperties: false`). That contract is
the single source of truth; this is a deliberate, small duplicate because the review
edit path does NOT call validate_document (that validator works on a whole document
with asset-ID dereferencing and a media opt-in, which is the wrong granularity here
and would couple Engineer D's review layer to Engineer C's pipeline contract).

DRIFT RISK: if nodes.schema.json / contract.py changes and this file does not, a
reviewer could save a kind change that validates here but fails at export. Keep this
file short and in sync with the contract.
"""

from rest_framework.exceptions import ValidationError

from .models import Node

Kind = Node.Kind


def validate_kind_payload(kind: str, content, extra, *, has_asset: bool) -> None:
    """Raise rest_framework ValidationError (-> HTTP 400) if content/extra are not
    valid for the target kind. `has_asset` is whether the node already carries a
    figure/media asset (source_ref has asset_key or asset_id).

    `kind` is assumed to already be a valid Node.Kind value (the serializer's
    ChoiceField rejects unknown kinds with a 400 before we get here).
    """
    if not isinstance(content, str) or not content.strip():
        raise ValidationError({"content": "Content must be a non-empty string."})
    if not isinstance(extra, dict):
        raise ValidationError({"extra": "Extra must be an object."})

    if kind == Kind.TEXT:
        _validate_text(extra)
    elif kind == Kind.CODE:
        _validate_code(extra)
    elif kind == Kind.EQUATION:
        _validate_equation(extra)
    elif kind == Kind.TABLE:
        _validate_table(extra)
    elif kind in (Kind.IMAGE, Kind.GRAPH):
        _validate_figure(extra, has_asset=has_asset)
    elif kind == Kind.AUDIO:
        _validate_audio(extra, has_asset=has_asset)
    elif kind == Kind.VIDEO:
        _validate_video(extra, has_asset=has_asset)


def _reject_unknown_keys(extra: dict, allowed: set) -> None:
    unknown = set(extra) - allowed
    if unknown:
        raise ValidationError({"extra": f"Unexpected field(s) for this kind: {', '.join(sorted(unknown))}."})


def _require_nonempty_str(extra: dict, key: str) -> None:
    value = extra.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValidationError({"extra": f"'{key}' must be a non-empty string."})


def _validate_text(extra: dict) -> None:
    # text takes only an optional heading_level: int 1-6 or null.
    _reject_unknown_keys(extra, {"heading_level"})
    if "heading_level" in extra:
        level = extra["heading_level"]
        if level is not None and not (isinstance(level, int) and not isinstance(level, bool) and 1 <= level <= 6):
            raise ValidationError({"extra": "'heading_level' must be an integer 1-6 or null."})


def _validate_code(extra: dict) -> None:
    _reject_unknown_keys(extra, {"language"})
    _require_nonempty_str(extra, "language")


def _validate_equation(extra: dict) -> None:
    # equation carries no extra fields.
    _reject_unknown_keys(extra, set())


def _validate_table(extra: dict) -> None:
    _reject_unknown_keys(extra, {"headers", "rows", "summary"})
    headers = extra.get("headers")
    if not isinstance(headers, list) or not headers or \
            any(not isinstance(h, str) or not h.strip() for h in headers):
        raise ValidationError({"extra": "'headers' must be a non-empty list of non-empty strings."})
    rows = extra.get("rows")
    if not isinstance(rows, list) or any(not isinstance(row, list) for row in rows):
        raise ValidationError({"extra": "'rows' must be a list of lists."})
    # rectangular: every row has exactly as many cells as there are headers.
    if any(len(row) != len(headers) for row in rows):
        raise ValidationError({"extra": "Every row must have the same number of cells as there are headers."})
    if "summary" in extra and not isinstance(extra["summary"], str):
        raise ValidationError({"extra": "'summary' must be a string."})


def _validate_figure(extra: dict, *, has_asset: bool) -> None:
    if not has_asset:
        raise ValidationError(
            {"kind": "Can't change to image/graph: this node has no figure asset to show."}
        )
    _reject_unknown_keys(extra, {"long_description"})
    _require_nonempty_str(extra, "long_description")


def _validate_audio(extra: dict, *, has_asset: bool) -> None:
    if not has_asset:
        raise ValidationError({"kind": "Can't change to audio: this node has no media asset."})
    _reject_unknown_keys(extra, {"transcript"})
    _require_nonempty_str(extra, "transcript")


def _validate_video(extra: dict, *, has_asset: bool) -> None:
    if not has_asset:
        raise ValidationError({"kind": "Can't change to video: this node has no media asset."})
    _reject_unknown_keys(extra, {"transcript", "visual_description"})
    _require_nonempty_str(extra, "transcript")
    _require_nonempty_str(extra, "visual_description")
