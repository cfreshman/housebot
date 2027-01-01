"""Image selection shared by spatial readers after the decision digest is checked."""
import hashlib
import math
import re

from question_evidence import canonical, wire_question


def parent_region(record, view):
    """The rectangle used by both ray construction and pin validation."""
    region = (view.get("region") or {}).get("normalized")
    answer = record.get("answer") or {}
    if answer.get("type") != "box":
        return region
    views = record["frame"].get("views") or [record["frame"]]
    expected = 0
    if 'presentation' in record:
        from indexed_boxes import validate_binding
        if validate_binding(record) is not view:
            raise ValueError("box view mismatch")
        expected = record['question']['imageIndex']
    if (len(views) != 1 or answer.get("coordinateFormat") != "normalized_xyxy"
            or answer.get("imageIndex", 0) != expected):
        raise ValueError("box does not identify one exact decision image")
    box = answer.get("box") or {}
    xy = [box.get(k) for k in ("left", "top", "right", "bottom")]
    if not all(type(x) in (int, float) and math.isfinite(x) and 0 <= x <= 1 for x in xy) or not (
        xy[0] < xy[2] and xy[1] < xy[3]
    ):
        raise ValueError("invalid decision box")
    # Use the effective normalized crop, which reflects parent-pixel rounding.
    # A full-frame box is already in parent coordinates.
    l, t, r, b = region if region is not None else [0., 0., 1., 1.]
    return [l + xy[0]*(r-l), t + xy[1]*(b-t), l + xy[2]*(r-l), t + xy[3]*(b-t)]


def selected_view(record, source):
    """Return the single matching view, or None for a conflicting or ambiguous source."""
    frame = record["frame"]
    views = frame.get("views") or [frame]
    question = record["question"]
    if 'sharedPresentation' in record:
        from mixed_stills import validate
        validate(record)
    if 'presentation' in record:
        from indexed_boxes import validate_binding
        v = validate_binding(record)
        return v if source is None or v["source"] == source else None
    if "imageIndex" not in question:
        matches = views if source is None else [v for v in views if v["source"] == source]
        return matches[0] if len(matches) == 1 else None

    # Only an explicit, immutable target can disambiguate multiple images of one
    # camera. In particular, answer.imageIndex for a box is a different field.
    index = question["imageIndex"]
    if not (
        record.get("questionBinding") == "subject-attribute-v1"
        and question.get("source") == "selected-images"
        and type(index) is int and 0 <= index < len(views)
        and hashlib.sha256(canonical(wire_question(question)).encode()).hexdigest()
            == record.get("wireQuestionSha256")
    ):
        raise ValueError("invalid stored question image binding")
    view = views[index]
    if source is not None and view["source"] != source:
        return None
    return view


def repeated_image(record, view):
    """Extra identity only for a repeated camera. Keep existing unique-view rays stable."""
    views = record["frame"].get("views") or []
    if 'presentation' in record:
        from indexed_boxes import validate_binding
        if validate_binding(record) is not view:
            raise ValueError("indexed view mismatch")
        return {"decisionImageIndex":record["question"]["imageIndex"],"decisionImageSha256":view["sha256"]}
    if sum(v["source"] == view["source"] for v in views) <= 1:
        return {}
    index = record["question"].get("imageIndex")
    digest = view.get("sha256")
    if not (type(index) is int and 0 <= index < len(views) and views[index] is view
            and isinstance(digest, str) and re.fullmatch(r"[a-f0-9]{64}", digest)):
        raise ValueError("repeated camera requires a bound image")
    return {"decisionImageIndex": index, "decisionImageSha256": digest}
