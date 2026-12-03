"""A single read-only, commit-pinned source packet shared by every reviewer."""
from bisect import bisect_right
import hashlib
import json
import re
from urllib.parse import quote

from app.review import ReviewReader
from app.connectors import scrub
from app.final_review_batches import citation_lines, encode, partition
from app.final_review_sources import SourceCheckpoint, blob_sha
from app.validation import github_link

MAX_PACKET_BYTES = 640_000  # serialized frozen packet (UTF-8 bytes)
MAX_SOURCE_BYTES = 300_000
MAX_RAW_BYTES = 400_000
MAX_CHANGED_FILES = 80
MAX_SOURCE_VERSIONS = 100
SINGLE_PACKET_BYTES = 48_000
# Saved line endings preserve exact source bytes without duplicating source text.
LINE_ENDINGS = {ending: label for label, ending in zip("_nbrvfcdexsu",
    ("", "\n", "\r\n", "\r", "\v", "\f", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029"), strict=True)}


def target(question, config):
    urls = re.findall(r"(?<![\w@:/+-])https://[^\s<>\"()]+", question, re.I)
    matches = []
    host = config.get("github", {}).get("url", "")
    for url in urls:
        parts = github_link(url.rstrip(".,"), host)
        if parts is None:
            continue
        match = re.fullmatch(r"/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/pull/([1-9][0-9]{0,19})/?", parts.path)
        if match is None and parts.hostname == "api.github.com":
            match = re.fullmatch(r"/repos/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/pulls/([1-9][0-9]{0,19})/?", parts.path)
        if match and not any(part in {".", ".."} for part in match[1].split("/")):
            matches.append((match[1].lower(), int(match[2])))
    return next(iter(set(matches))) if len(set(matches)) == 1 else None


async def read_manifest(services, repo, pull, check):
    reader = ReviewReader(services)
    page, identity, pages, paths = 1, None, [], set()
    while page:
        check()
        manifest = (await reader.manifest({"repo": repo, "pull": pull, "page": page}, include_blob_ids=True))["data"]
        if manifest["api_limit_reached"]:
            raise ValueError("The PR exceeds GitHub's changed-file API limit; complete review is unavailable.")
        if manifest["changed_files"] > MAX_CHANGED_FILES or len(reader.expected) > MAX_CHANGED_FILES:
            raise ValueError(f"Final Review supports up to {MAX_CHANGED_FILES} changed files. No model review was started.")
        current = {"head": manifest["head_sha"], "base": manifest["base_sha"],
                   "target_base": manifest["target_base_sha"], "changed_files": manifest["changed_files"]}
        if identity is not None and current != identity:
            raise ValueError("The PR changed during manifest collection. No model review was started.")
        identity = current
        for row in manifest["files"]:
            if row["path"] in paths or row["status"] not in {"added", "modified", "removed", "renamed", "changed", "copied", "unchanged"}:
                raise ValueError("The PR manifest has duplicate paths or an unsupported changed-file status.")
            paths.add(row["path"])
        pages.append({"page": page, "files": manifest["files"]})
        page = manifest["next_page"]
    if not reader.manifest_complete():
        raise ValueError("The PR file manifest is incomplete. No model review was started.")
    if len({key for values in reader.expected.values() for key in values}) > MAX_SOURCE_VERSIONS:
        raise ValueError(f"This PR requires more than {MAX_SOURCE_VERSIONS} source versions. No model review was started.")
    return reader, {**identity, "manifest": pages}


async def recheck_manifest(services, repo, pull, check, frozen):
    _, current = await read_manifest(services, repo, pull, check)
    if current != frozen:
        raise ValueError("The PR changed (head, base, or manifest). Retry against the current PR.")


async def collect(services, repo, pull, config, check, *, store=None, cid=None, batches_out=None, manifest_state=None):
    reader, manifest = manifest_state or await read_manifest(services, repo, pull, check)
    reader.source_checkpoint = SourceCheckpoint.for_review(store, cid, reader, check)
    head_blobs = {row["path"]: row["blob_sha"] for page in manifest["manifest"] for row in page["files"]
                  if row["status"] != "removed" and "blob_sha" in row}
    sources, originals, total, raw_total, characters = [], [], 0, 0, 0
    for key in dict.fromkeys(key for values in reader.expected.values() for key in values):
        repo_name, path, commit = key
        check()
        args = {"repo": repo_name, "path": path, "ref": commit}
        expected_blob = head_blobs.get(path) if commit == manifest["head"] else None
        saved = await reader.source_checkpoint.load(key) if reader.source_checkpoint else None
        complete = False
        if saved:
            text, sha, _, through = saved
            reader.remember_text(key, text, sha, len(text.encode()), [(0, through)])
            complete = through == len(text)
            if not complete:
                offsets = reader.files[key]["offsets"]
                index = bisect_right(offsets, through) - 1
                args.update(start_line=index + 1, start_column=through - offsets[index])
        try:
            while not complete:
                check()
                result = await reader.file(args, max_bytes=min(MAX_SOURCE_BYTES, MAX_RAW_BYTES - raw_total),
                                           cap_reason="remaining total or individual Final Review source byte limit",
                                           expected_blob=expected_blob)
                if result["data"]["read_complete"]:
                    break
                args.update(start_line=result["data"]["next_line"],
                            start_column=result["data"]["next_column"])
        except ValueError as exc:
            check()
            raise ValueError(scrub(f"Final Review could not read {path} at {commit}: {exc}", config)) from exc
        value = reader.files[key]
        raw = value["text"].encode()
        if blob_sha(raw) != value["blob_sha"] or (expected_blob is not None and expected_blob != value["blob_sha"]):
            raise ValueError(scrub(f"GitHub source bytes do not match the pinned blob for {path}. No model review was started.", config))
        if len(raw) > MAX_SOURCE_BYTES or raw_total + len(raw) > MAX_RAW_BYTES:
            raise ValueError(scrub(f"{path} exceeds the remaining total or individual Final Review source byte limit.", config))
        raw_total += len(raw)
        characters += len(value["text"])
        base_url = services.section("github")["url"].rstrip("/")
        url = f"{base_url}/repos/{repo_name}/contents/{quote(path, safe='/')}?ref={commit}"
        lines = value["text"].splitlines()
        endings = "".join(LINE_ENDINGS[full[len(line):]] for full, line in
                          zip(value["text"].splitlines(keepends=True), lines, strict=True))
        digest = hashlib.sha256(raw).hexdigest()
        source = {"path": path, "commit": commit, "sha256": hashlib.sha256("\n".join(lines).encode()).hexdigest(),
                  "raw_sha256": digest, "blob_sha": value["blob_sha"], "line_count": len(lines),
                  "characters": len(value["text"]), "bytes": len(raw), "lines": lines, "line_endings": endings, "url": url}
        original = {"path": path, "commit": commit, "text": value["text"], "sha256": digest}
        if scrub(original, config) != original or scrub(source, config) != source:
            raise ValueError("A required source contains protected content. Complete source review is unavailable.")
        total += len(encode(source))
        if total > MAX_PACKET_BYTES:
            raise ValueError("This PR exceeds the final-review source packet limit. No partial packet was sent to models.")
        originals.append(original)
        sources.append(source)
    await recheck_manifest(services, repo, pull, check, manifest)
    check()
    coverage = reader.coverage()["data"]
    if not coverage["complete_pr_read"]:
        raise ValueError("Required changed-source coverage is incomplete. No model review was started.")
    packet = {"repo": repo, "pull": pull, **manifest, "sources": sources,
              "coverage": {key: coverage[key] for key in (
                   "manifest_complete", "source_count", "missing_source_count", "complete_pr_read", "note")}}
    if scrub(packet, config) != packet:
        raise ValueError("The frozen PR manifest contains protected content. No model review was started.")
    batches = partition(originals)
    packet["coverage"].update(raw_bytes=raw_total, characters=characters, batch_count=len(batches))
    packet["batches"] = [{**{key: batch[key] for key in ("id", "sha256")},
                          "ranges": [{key: value for key, value in piece.items() if key != "text"}
                                     for piece in batch["segments"]]} for batch in batches]
    if len(encode(packet)) > MAX_PACKET_BYTES:
        raise ValueError("This PR exceeds the final-review source packet limit. No model review was started.")
    packet["hash"] = hashlib.sha256(json.dumps(packet, sort_keys=True).encode()).hexdigest()
    if batches_out is not None and (len(batches) > 1 or len(encode(packet)) > SINGLE_PACKET_BYTES):
        batches_out.extend(batches)
    return packet


def validate_report(text, packet, *, batch=None):
    """Validate citations structurally; this does not prove the claim is correct."""
    value = json.loads(text.strip().removeprefix("```json").removesuffix("```").strip())
    if not isinstance(value, dict) or set(value) != {"summary", "findings", "gaps"}:
        raise ValueError("Reviewer report did not follow the evidence format.")
    if (not isinstance(value["summary"], str) or not value["summary"].strip() or len(value["summary"]) > 3000
            or not isinstance(value["gaps"], list) or len(value["gaps"]) > 30
            or any(not isinstance(item, str) or len(item) > 2000 for item in value["gaps"])
            or not isinstance(value["findings"], list) or len(value["findings"]) > 30):
        raise ValueError("Reviewer report exceeds its limits.")
    sources = {(s["path"], s["commit"]): s for s in packet["sources"]}
    visible = citation_lines(batch) if batch is not None else None
    for finding in value["findings"]:
        if not isinstance(finding, dict) or set(finding) != {"severity", "path", "commit", "line", "quote", "claim", "scenario", "suggestion"}:
            raise ValueError("Reviewer finding is missing evidence fields.")
        if (any(not isinstance(finding[k], str) or len(finding[k]) > 3000
                for k in ("severity", "path", "commit", "quote", "claim", "scenario", "suggestion"))
                or finding["severity"] not in {"P0", "P1", "P2", "P3"}):
            raise ValueError("Reviewer finding has invalid fields.")
        source = sources.get((finding["path"], finding["commit"]))
        line = finding["line"]
        if (not source or type(line) is not int or not 1 <= line <= len(source["lines"])
                or not finding["quote"].strip() or finding["quote"] not in source["lines"][line - 1]):
            raise ValueError("Reviewer cited a line/quote outside the shared source snapshot.")
        if visible is not None and not any(finding["quote"] in part for part in visible.get(
                (finding["path"], finding["commit"], line), ())):
            raise ValueError("Reviewer cited evidence outside its assigned source batch.")
    return value
