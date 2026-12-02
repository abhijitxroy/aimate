"""Durable evidence cursors for exact, completed Jenkins builds."""
import asyncio
import hashlib
import json
import os
import re

from cryptography.fernet import InvalidToken

SERVICE = "jenkins"
MAX_PAGES = 128
SUITES_PER_PAGE = 5
TOOL_NAME = "read_jenkins_build_evidence"
TOOL = {
    "name": TOOL_NAME,
    "description": ("Read multi-page evidence from a completed numbered Jenkins build. Use log for console bytes "
                    "or report for JUnit suites and sampled cases. Omit start to continue at the saved frontier. "
                    "If an earlier result was interrupted, replay its saved page start before drawing conclusions."),
    "input_schema": {"type": "object", "properties": {
        "job": {"type": "string"}, "build": {"type": "integer"},
        "kind": {"type": "string", "enum": ["log", "report"]}, "start": {"type": "integer"},
    }, "required": ["job", "build", "kind"], "additionalProperties": False},
}


def enabled():
    return os.environ.get("AIMATE_JENKINS_CHECKPOINTS_ENABLED") != "0"


def tools(config):
    service = config.get(SERVICE, {})
    return [TOOL] if (enabled() and not config.get("_private") and not config.get("_public_showcase")
                      and service.get("token") and service.get("url")) else []


def install(store):
    store.db.execute("""CREATE TABLE IF NOT EXISTS jenkins_checkpoints (
        conversation TEXT NOT NULL, target TEXT NOT NULL, encrypted TEXT NOT NULL,
        PRIMARY KEY (conversation, target))""")


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class Checkpoints:
    def __init__(self, store, cid, config, services):
        self.store, self.cid, self.config, self.services = store, cid, config, services
        self.scope = store.connection_fingerprint(config, SERVICE)
        self.verified = {}
        self.lock = asyncio.Lock()

    def snapshot(self, target):
        rows = self.store.rows("""
            SELECT j.encrypted,
                (SELECT max(created) FROM conversation_revisions WHERE conversation=c.id) AS revision
            FROM conversations c LEFT JOIN jenkins_checkpoints j
            ON j.conversation=c.id AND j.target=? WHERE c.id=?
        """, (target, self.cid))
        if not rows:
            raise ValueError("Conversation not found")
        return rows[0]["encrypted"], rows[0]["revision"]

    def load(self, target, saved):
        if saved is None:
            return None
        try:
            if not isinstance(saved, str):
                raise ValueError("Invalid checkpoint record")
            cid, key, scope, timestamp, pages = json.loads(self.store.cipher.decrypt(saved.encode()))
            if (cid, key) != (self.cid, target):
                raise ValueError("Checkpoint binding changed")
            if type(timestamp) is not int or not isinstance(pages, list) or not 0 < len(pages) <= MAX_PAGES:
                raise ValueError("Invalid checkpoint shape")
            offset = 0
            for index, (start, end, complete, checksum, summary) in enumerate(pages):
                if (type(start) is not int or start != offset or type(end) is not int or end < start
                        or (end == start and not complete) or type(complete) is not bool
                        or (complete and index != len(pages) - 1)
                        or not re.fullmatch(r"[0-9a-f]{64}", checksum)
                        or summary != pages[0][4]):
                    raise ValueError("Invalid checkpoint range")
                offset = end
        except (InvalidToken, ValueError, TypeError):
            raise ValueError("Jenkins checkpoint could not be verified. Start the evidence read in a new chat.") from None
        return scope, timestamp, pages

    async def identity(self, path, build):
        result = await self.services.read(
            SERVICE, path + "/api/json", {"tree": "number,building,timestamp"}, jenkins_checkpoint=True)
        data = result["data"]
        if (not isinstance(data, dict) or type(data.get("number")) is not int or data["number"] != int(build)
                or data.get("building") is not False or type(data.get("timestamp")) is not int
                or data["timestamp"] <= 0):
            raise ValueError("A durable Jenkins checkpoint requires matching metadata for a completed numbered build.")
        return data["timestamp"]

    async def page(self, url, kind, start):
        summary = None
        if kind == "log":
            data = (await self.services.read(SERVICE, url, {"start": start}, jenkins_checkpoint=True))["data"]
            raw_end = data.get("next_start") if isinstance(data, dict) else None
            if (not isinstance(raw_end, str) or not re.fullmatch(r"[0-9]{1,18}", raw_end)
                    or type(data.get("more_data")) is not bool or not isinstance(data.get("text"), str)):
                raise ValueError("Jenkins did not supply a verifiable log cursor.")
            end, complete = int(raw_end), not data["more_data"]
            if end < start or (end == start and (not complete or data["text"])):
                raise ValueError("Jenkins log cursor regressed or made no progress.")
        else:
            data = (await self.services.read(
                SERVICE, url, {"tree": report_fields(start)}, jenkins_checkpoint=True))["data"]
            totals = ("totalCount", "failCount", "skipCount")
            if (not isinstance(data, dict) or any(type(data.get(key)) is not int or data[key] < 0 for key in totals)
                    or not isinstance(data.get("suites"), list) or len(data["suites"]) > SUITES_PER_PAGE):
                raise ValueError("Jenkins did not honor the bounded test-report query.")
            suites = data["suites"]
            if any(not isinstance(suite, dict) or not isinstance(suite.get("cases"), list)
                   or len(suite["cases"]) > 10 or not all(isinstance(case, dict) for case in suite["cases"])
                   for suite in suites):
                raise ValueError("Jenkins did not honor the bounded test-case query.")
            if len(json.dumps(data, ensure_ascii=False)) > 20_000:
                raise ValueError("Jenkins report page exceeds the evidence budget. No checkpoint was advanced.")
            end, complete = start + len(suites), len(suites) < SUITES_PER_PAGE
            summary = [data[key] for key in totals]
        return data, [start, end, complete, digest(data), summary]

    def recheck(self, target, snapshot):
        check = getattr(self.services, "access_check", None)
        if check:
            check()
        if (self.snapshot(target) != snapshot
                or self.store.connection_fingerprint(self.store.config(), SERVICE) != self.scope):
            raise ValueError("Jenkins checkpoint or connection changed during the read. Retry with fresh settings.")

    def commit(self, target, snapshot, timestamp, pages):
        state = self.store.cipher.encrypt(json.dumps(
            [self.cid, target, self.scope, timestamp, pages]).encode()).decode()
        with self.store.lock, self.store.db:
            self.store.db.execute("BEGIN IMMEDIATE")
            self.recheck(target, snapshot)
            self.store.db.execute("INSERT OR REPLACE INTO jenkins_checkpoints VALUES (?,?,?)",
                                  (self.cid, target, state))
        return state

    async def read(self, args):
        if not tools(self.config) or not isinstance(args, dict):
            raise ValueError("Durable Jenkins evidence is unavailable.")
        if not {"job", "build", "kind"} <= args.keys() <= {"job", "build", "kind", "start"}:
            raise ValueError("Provide a Jenkins job, build number, and evidence kind.")
        kind, requested = args["kind"], args.get("start")
        if kind not in ("log", "report") or ("start" in args and (type(requested) is not int or requested < 0)):
            raise ValueError("Choose log or report and an optional nonnegative saved page start.")
        build = args["build"]
        if type(build) is not int or not 1 <= build <= 2_147_483_647:
            raise ValueError("Use a positive Jenkins build number.")
        path = f"{self.services.job_path(args['job'])}/{build}"
        url = path + ("/logText/progressiveText" if kind == "log" else "/testReport/api/json")
        target = digest([path, kind])
        async with self.lock:
            snapshot = self.snapshot(target)
            saved = snapshot[0]
            loaded = self.load(target, saved)
            timestamp = await self.identity(path, build)
            reset = loaded is not None and loaded[:2] != (self.scope, timestamp)
            pages = loaded[2] if loaded is not None and not reset else []
            frontier = pages[-1][1] if pages else 0
            finished = bool(pages and pages[-1][2])
            existing = next((page for page in pages if page[0] == requested), None)
            if requested is not None and existing is None and (requested != frontier or finished):
                raise ValueError(f"Use a saved page start or omit start to continue at {frontier}.")
            if len(pages) >= MAX_PAGES and not finished and existing is None:
                raise ValueError("The durable page limit was reached. Remaining Jenkins evidence is unverified.")

            # A fresh turn must verify the full saved prefix before trusting its cursor.
            data = None
            if pages and self.verified.get(target) != saved:
                for previous in pages:
                    observed, descriptor = await self.page(url, kind, previous[0])
                    if descriptor != previous:
                        raise ValueError("Jenkins evidence changed at a saved page. Start a fresh read in a new chat.")
                    if previous == existing:
                        data = observed
            if existing and data is None:
                data, descriptor = await self.page(url, kind, existing[0])
                if descriptor != existing:
                    raise ValueError("Jenkins evidence changed at a saved page. Start a fresh read in a new chat.")
            added = existing is None and not finished
            if added:
                data, descriptor = await self.page(url, kind, frontier)
                if kind == "report" and pages and (descriptor[4] != pages[0][4]
                        or any(page[3] == descriptor[3] for page in pages)):
                    raise ValueError("Jenkins report totals changed or the server repeated a suite page.")
                pages = [*pages, descriptor]
            if await self.identity(path, build) != timestamp:
                raise ValueError("Jenkins build changed during the read. Retry from the numbered build.")
            if added:
                saved = self.commit(target, snapshot, timestamp, pages)
            else:
                self.recheck(target, snapshot)
            self.verified[target] = saved
            return {"source": self.config[SERVICE]["url"].rstrip("/") + url, "data": data,
                    "checkpoint": {"kind": kind, "build": build, "timestamp": timestamp,
                                   "page_start": existing[0] if existing else frontier if added else None,
                                   "next_start": pages[-1][1], "pages_saved": len(pages),
                                   "page_starts": [page[0] for page in pages],
                                   "complete": pages[-1][2], "restarted_at_zero": reset,
                                   "scope": ("console bytes" if kind == "log" else
                                             "test suites with at most ten sampled cases per suite")}}


def report_fields(start):
    return ("totalCount,failCount,skipCount,suites[name,cases[className,name,status]{0,10}]"
            f"{{{start},{start + SUITES_PER_PAGE}}}")


def check_request(service, path, params):
    match = re.fullmatch(r"(?:/job/[^/]+)+/[1-9][0-9]*/(api/json|logText/progressiveText|testReport/api/json)", path)
    if not enabled() or service != SERVICE or not match:
        raise ValueError("Use an enabled, numbered Jenkins checkpoint endpoint.")
    endpoint = match[1]
    if endpoint == "logText/progressiveText":
        start = params.get("start")
        valid = set(params) == {"start"} and type(start) is int and 0 <= start < 10**18
    elif endpoint == "api/json":
        valid = params == {"tree": "number,building,timestamp"}
    else:
        query = params.get("tree")
        bounds = re.search(r"\{([0-9]{1,5}),[0-9]{1,5}\}$", query) if isinstance(query, str) else None
        valid = set(params) == {"tree"} and bounds and query == report_fields(int(bounds[1]))
    if not valid:
        raise ValueError("Use the bounded Jenkins checkpoint query.")


def validate_log_response(headers, start, size, capped):
    raw_end = headers.get("x-text-size", "")
    more = headers.get("x-more-data", "").strip().lower()
    content_type = headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if (not re.fullmatch(r"[0-9]{1,18}", raw_end) or more not in ("", "true", "false")
            or content_type not in ("", "text/plain")):
        raise ValueError("Jenkins did not supply a verifiable log cursor.")
    end = int(raw_end)
    if end < start + size or (not capped and end != start + size):
        raise ValueError("Jenkins log cursor does not match the received bytes. No checkpoint was advanced.")
