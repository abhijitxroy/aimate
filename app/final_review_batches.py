"""Deterministic, lossless partitions of pinned Final Review source text."""
from bisect import bisect_right
from hashlib import sha256
import json

# Count serialized UTF-8 bytes, including escaping and segment metadata.
MAX_BATCH_BYTES = 56_000
MAX_BATCHES = 8


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")


def line_offsets(text):
    offsets = [0]
    for line in text.splitlines(keepends=True):
        offsets.append(offsets[-1] + len(line))
    return offsets


def segment(source, offsets, start, end):
    line = bisect_right(offsets, start) - 1
    return {"path": source["path"], "commit": source["commit"], "start_line": line + 1,
            "start_column": start - offsets[line], "start_offset": start, "end_offset": end,
            "text": source["text"][start:end]}


def split_end(source, offsets, start, budget):
    low, high = start + 1, min(len(source["text"]), start + budget)
    while low <= high:
        middle = (low + high) // 2
        if len(encode(segment(source, offsets, start, middle))) <= budget:
            low = middle + 1
        else:
            high = middle - 1
    if high <= start:
        raise ValueError("Final Review source metadata exceeds the evidence batch limit.")
    # Preserve a line if it fits on its own. Otherwise use the available bytes
    # and continue that line by column in the next batch.
    boundary = bisect_right(offsets, high) - 1
    line_end = offsets[boundary]
    if line_end > start and len(encode(segment(source, offsets, line_end, offsets[boundary + 1]))) <= budget:
        return line_end
    text = source["text"]
    if high < len(text) and text[high - 1:high + 1] == "\r\n":
        high -= 1
    if high <= start:
        raise ValueError("Final Review evidence batch cannot fit a complete line ending.")
    return high


def partition(sources, *, limit=MAX_BATCH_BYTES, max_batches=MAX_BATCHES):
    batches, pieces, used = [], [], 2  # JSON array brackets

    def flush():
        nonlocal pieces, used
        if len(batches) >= max_batches:
            raise ValueError(f"Final Review requires more than {max_batches} evidence batches. "
                             "No model review was started.")
        batches.append({"id": len(batches) + 1, "sha256": sha256(encode(pieces)).hexdigest(),
                        "segments": pieces})
        pieces, used = [], 2

    for source in sources:
        text = source["text"]
        offsets = line_offsets(text)
        start = 0
        while True:
            remaining = segment(source, offsets, start, len(text))
            size = len(encode(remaining))
            if pieces and used + 1 + size > limit:
                flush()
            if size + 2 > limit:
                end = split_end(source, offsets, start, limit - 2)
                remaining = segment(source, offsets, start, end)
                size = len(encode(remaining))
            used += size + bool(pieces)
            pieces.append(remaining)
            start = remaining["end_offset"]
            if start == len(text):
                break
            flush()
    if pieces or not batches:
        flush()
    verify_partition(sources, batches, limit=limit)
    return batches


def verify_partition(sources, batches, *, limit=MAX_BATCH_BYTES):
    """Prove that every required source reassembles in order with its original hash."""
    all_pieces = iter(piece for batch in batches for piece in checked_segments(batch, limit))
    identities = set()
    for source in sources:
        identity = source["path"], source["commit"]
        if identity in identities:
            raise ValueError("Duplicate source version in Final Review evidence.")
        identities.add(identity)
        text = source["text"]
        offsets = line_offsets(text)
        cursor, digest = 0, sha256()
        while True:
            piece = next(all_pieces, None)
            end = piece["end_offset"] if piece else None
            if (type(end) is not int or not cursor <= end <= len(text) or (end == cursor and text)
                    or piece != segment(source, offsets, cursor, end)):
                raise ValueError("Final Review evidence has missing, overlapping or out-of-order source ranges.")
            digest.update(piece["text"].encode("utf-8"))
            cursor = end
            if cursor == len(text):
                break
        if digest.hexdigest() != source["sha256"]:
            raise ValueError("Reassembled Final Review evidence failed its source hash check.")
    if next(all_pieces, None) is not None:
        raise ValueError("Final Review evidence contains an unaccounted source range.")
    if [batch["id"] for batch in batches] != list(range(1, len(batches) + 1)):
        raise ValueError("Final Review batch identities are out of order.")


def checked_segments(batch, limit):
    serialized = encode(batch["segments"])
    if len(serialized) > limit or sha256(serialized).hexdigest() != batch["sha256"]:
        raise ValueError("Final Review evidence batch failed its size or hash check.")
    return batch["segments"]


def citation_lines(batch):
    """Index the visible fragments by their exact original path, commit and line."""
    result = {}
    for piece in batch["segments"]:
        for line, fragment in enumerate(piece["text"].splitlines(), piece["start_line"]):
            key = piece["path"], piece["commit"], line
            result.setdefault(key, []).append(fragment)
    return result
