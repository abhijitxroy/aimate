"""Signed approval and durable reservations for the isolated REV-03 pilot."""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from fnmatch import fnmatchcase
from hashlib import sha256
import hmac
import json
from pathlib import Path, PurePosixPath
import re
import secrets
import sqlite3
from urllib.parse import urlsplit

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


class Blocked(ValueError):
    """A fixed diagnostic safe to display without showing configuration or source."""


SLOTS = {
    "P:A": "A", "P:B": "B", "P:C": "C",
    "S:review:A": "A", "S:review:C": "C", "S:lead": "A",
    "L:review:1:A": "A", "L:review:1:B": "B", "L:lead:1": "A",
    "L:review:2:A": "A", "L:review:2:B": "B", "L:lead:2": "A", "L:synthesis": "A",
}
ROUTES = {"A": "bedrock", "B": "gemini", "C": "chatgpt", "G": "bedrock-openai"}
COUNTERS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
PREDECESSORS = {
    "P:B": ("P:A",), "P:C": ("P:A", "P:B"),
    "S:lead": ("S:review:A", "S:review:C"),
    "L:lead:1": ("L:review:1:A", "L:review:1:B"),
    "L:review:2:A": ("L:lead:1",), "L:review:2:B": ("L:lead:1",),
    "L:lead:2": ("L:review:2:A", "L:review:2:B"),
    "L:synthesis": ("L:lead:1", "L:lead:2"),
}
MILESTONE_STAGES = {
    "S:complete": ("S:", 3), "L:paused": ("L:", 6), "L:complete": ("L:", 7),
}


def require(condition, message):
    if not condition:
        raise Blocked(message)


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode()


def digest(value):
    return sha256(encode(value)).hexdigest()


def now_utc():
    return datetime.now(timezone.utc)


def utc(value):
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def monthly_receipt(measured, now):
    require(isinstance(measured, dict), "Monthly usage data is unavailable.")
    month = now.astimezone(timezone.utc).strftime("%Y-%m")
    require(measured.get("month") == month, "Monthly usage does not match the current UTC month.")
    budget = measured.get("budget")
    require(isinstance(budget, dict) and budget.get("mode") == "stop", "Stop mode is required.")
    threshold, subtotal = budget.get("monthly_usd"), measured.get("estimated_usd")
    require(type(threshold) in (int, float) and 0 < threshold < float("inf"),
            "A positive finite stop threshold is required.")
    require(type(subtotal) in (int, float) and 0 < subtotal < float("inf"),
            "A positive finite monthly subtotal is required.")
    require(measured.get("cost_coverage") == "complete"
            and count(measured.get("unpriced_requests"), 0, 0)
            and count(measured.get("missing_usage_calls"), 0, 0),
            "Monthly usage coverage is incomplete.")
    require(threshold <= subtotal and measured.get("budget_status") == "reached",
            "The verified monthly subtotal has not reached the stop threshold.")
    return {"month": month, "budget": {"mode": "stop", "monthly_usd": threshold}, "estimated_usd": subtotal,
            "budget_status": "reached", "cost_coverage": "complete", "unpriced_requests": 0, "missing_usage_calls": 0}


def text(value):
    return (isinstance(value, str) and bool(value.strip()) and len(value) <= 4096
            and not re.search(r"<[^>]*>|\b(?:todo|tbd|placeholder|unknown|unapproved|pending)\b", value, re.I))


def hex_id(value, length=40):
    return isinstance(value, str) and bool(re.fullmatch(fr"[a-f0-9]{{{length}}}", value)) and bool(value.strip("0"))


def count(value, low=1, high=2**53):
    return type(value) is int and low <= value <= high


def fields(value, *keys):
    require(isinstance(value, dict) and value.keys() == set(keys), "Approval fields are incomplete or unsupported.")


def https(value):
    if not text(value):
        return False
    u = urlsplit(value)
    return u.scheme == "https" and u.hostname and not (u.username or u.password or u.query or u.fragment or u.port)


def path_allowed(value, scope):
    normalized = PurePosixPath(value)
    return (bool(normalized.parts) and value == normalized.as_posix() and not normalized.is_absolute()
            and not {".", ".."}.intersection(normalized.parts) and "\\" not in value and ":" not in value
            and any(fnmatchcase(value, item) for item in scope["allow"])
            and not any(fnmatchcase(value.casefold(), item.casefold()) for item in scope["exclude"]))


def source_map(sources):
    return sorted([{key: item[key] for key in ("path", "commit", "blob_sha", "raw_sha256", "bytes")}
                   for item in sources], key=lambda row: (row["path"], row["commit"]))


def validate_scope(scope):
    fields(scope, "repo", "pull", "url", "github_api", "manifest", "sources", "allow", "exclude",
           "max_files", "max_raw_bytes", "max_source_bytes", "snapshot_sha256", "chat_id", "classification",
           "processing_scope", "destinations", "max_packet_bytes")
    require(isinstance(scope["repo"], str) and re.fullmatch(r"[a-z0-9_.-]+/[a-z0-9_.-]+", scope["repo"])
            and not {".", ".."}.intersection(scope["repo"].split("/")) and count(scope["pull"])
            and scope["url"] == f"https://github.com/{scope['repo']}/pull/{scope['pull']}"
            and scope["github_api"] == "https://api.github.com" and not scope["repo"].startswith("intel")
            and scope["classification"] == "public-non-sensitive" and scope["processing_scope"] == "pinned-pr-only"
            and text(scope["chat_id"]) and hex_id(scope["snapshot_sha256"], 64), "PR or source scope is invalid.")
    for key in ("allow", "exclude"):
        require(isinstance(scope[key], list) and all(text(p) for p in scope[key]), "Invalid path policy.")
    require(scope["allow"] and count(scope["max_files"], high=79)
            and count(scope["max_raw_bytes"], high=399_999)
            and count(scope["max_source_bytes"], high=min(299_999, scope["max_raw_bytes"]))
            and count(scope["max_packet_bytes"], high=639_999), "Lower pilot source limits are required.")
    manifest = scope["manifest"]
    fields(manifest, "head", "base", "target_base", "changed_files", "manifest")
    pins = [manifest[k] for k in ("head", "base", "target_base")]
    require(all(hex_id(p) for p in pins) and count(manifest["changed_files"], high=scope["max_files"])
            and isinstance(manifest["manifest"], list), "Invalid PR pins or file count.")
    files = []
    matches = set()
    for number, page in enumerate(manifest["manifest"], 1):
        fields(page, "page", "files")
        require(page["page"] == number and isinstance(page["files"], list) and page["files"], "Invalid manifest page.")
        for row in page["files"]:
            files.append(row["path"])
            require(path_allowed(row["path"], scope), "A changed path is excluded or out of scope.")
            for item in row["sources"]:
                require(item["ref"] in (manifest["head"], manifest["base"])
                        and path_allowed(item["path"], scope), "A required source is excluded or out of scope.")
                matches.add((item["path"], item["ref"]))
    require(len(files) == len(set(files)) == manifest["changed_files"] and matches,
            "Changed-file manifest is incomplete or inconsistent.")
    sources = scope["sources"]
    require(isinstance(sources, list) and sources == source_map(sources)
            and len(sources) == len(matches) <= 100, "Approved source identities are incomplete.")
    for row in sources:
        require((row["path"], row["commit"]) in matches and hex_id(row["blob_sha"])
                and hex_id(row["raw_sha256"], 64) and count(row["bytes"], 0, scope["max_source_bytes"]),
                "Invalid source identity or byte limit.")
        matches.remove((row["path"], row["commit"]))
    require(sum(row["bytes"] for row in sources) <= scope["max_raw_bytes"], "Source byte allowance exceeded.")


def validate_quota(quota, attempts, current):
    fields(quota, "source", "observed_at", "resets_at", "valid_until", "remaining_attempts", "unit", "certain")
    require(text(quota["source"]) and quota["certain"] is True and quota["unit"] == "bounded-attempts"
            and count(quota["remaining_attempts"], attempts)
            and utc(quota["observed_at"]) <= current < utc(quota["valid_until"]) <= utc(quota["resets_at"]),
            "Current, certain quota evidence is required.")


def validate_route(name, route, attempts, current):
    fields(route, "provider", "account_alias", "owner", "profile_id", "model", "endpoint", "region",
           "binding_sha256", "quota", "attempts", "allocation_usd_micros", "pricing", "max_input_bytes",
           "max_output_tokens", "operator_controls")
    require(route["provider"] == ROUTES[name] and type(route["attempts"]) is int and route["attempts"] == attempts
            and all(text(route[key]) for key in ("account_alias", "owner", "profile_id", "model", "region",
                                                  "operator_controls"))
            and https(route["endpoint"]) and hex_id(route["binding_sha256"], 64)
            and count(route["max_input_bytes"], high=108_000), "Provider, model or account scope is incomplete.")
    validate_quota(route["quota"], attempts, current)
    if name == "C":
        require(route["allocation_usd_micros"] == 0 and route["pricing"] is None and route["max_output_tokens"] is None,
                "ChatGPT must have separate subscription and output-limit approval.")
        return
    require(count(route["allocation_usd_micros"]) and count(route["max_output_tokens"], high=8192),
            "Approved spend and output limits are required.")
    price = route["pricing"]
    fields(price, "source", "observed_at", "valid_until", "rates_usd_micros_per_million", "token_bounds",
           "extra_exposure_usd_micros", "minimum_exposure_usd_micros")
    require(text(price["source"]) and utc(price["observed_at"]) <= current < utc(price["valid_until"])
            and count(price["extra_exposure_usd_micros"], 0) and count(price["minimum_exposure_usd_micros"]),
            "Valid, dated pricing and bounded exposure are required.")
    for key in ("rates_usd_micros_per_million", "token_bounds"):
        fields(price[key], *COUNTERS)
        require(all(count(v, 0) for v in price[key].values()), "Invalid approved pricing or token bounds.")
    require(price["token_bounds"]["input_tokens"] >= route["max_input_bytes"]
            and price["token_bounds"]["output_tokens"] >= route["max_output_tokens"]
            and reservation_cost(route) <= route["allocation_usd_micros"], "Approved pricing cannot cover one call.")


def reservation_cost(route):
    price = route["pricing"]
    if price is None:
        return 0
    product = sum(price["rates_usd_micros_per_million"][k] * price["token_bounds"][k] for k in COUNTERS)
    return max(price["minimum_exposure_usd_micros"], (product + 999_999) // 1_000_000
               + price["extra_exposure_usd_micros"])


def validate(data, sheet, current):
    require(isinstance(data, dict) and data.get("authorized") is True, "Live execution is UNAPPROVED.")
    fields(data, "authorized", "schema", "revision", "approval_document_sha256", "approved_at", "expires_at",
           "approver", "checkout_commit", "pilot", "sources", "providers", "diagnostic", "workspace")
    lines = sheet.decode().splitlines()
    require(type(data["schema"]) is int and data["schema"] == 1 and count(data["revision"]) and text(data["approver"])
            and utc(data["approved_at"]) <= current < utc(data["expires_at"])
            and hex_id(data["checkout_commit"]) and hex_id(data["approval_document_sha256"], 64)
            and sha256(sheet).hexdigest() == data["approval_document_sha256"]
            and [line for line in lines if line.startswith("Approval revision:")] == [f"Approval revision: {data['revision']}"]
            and [line for line in lines if line.startswith("Execution:")] == ["Execution: APPROVED"]
            and isinstance(data["workspace"], dict) and data["workspace"].keys() == {"name", "key_sha256"}
            and isinstance(data["workspace"]["name"], str)
            and re.fullmatch(r"[a-z][a-z0-9-]{0,39}", data["workspace"]["name"])
            and hex_id(data["workspace"]["key_sha256"], 64),
            "Approval is expired, mismatched or incomplete.")
    pilot = data["pilot"]
    fields(pilot, "attempts", "scenario_attempts", "usd_ceiling_micros", "usage_policy", "evidence_retention")
    require(type(pilot["attempts"]) is int and pilot["attempts"] == 13
            and isinstance(pilot["scenario_attempts"], dict)
            and all(type(n) is int for n in pilot["scenario_attempts"].values())
            and pilot["scenario_attempts"] == {"E": 0, "P": 3, "S": 3, "M": 0, "L": 7}
            and pilot["usage_policy"] == "retain-full-reservation" and count(pilot["usd_ceiling_micros"])
            and text(pilot["evidence_retention"]), "The fixed pilot envelope or exposure policy was changed.")
    fields(data["sources"], "S", "L")
    for key, destinations in (("S", ["A", "C"]), ("L", ["A", "B"])):
        scope = data["sources"][key]
        validate_scope(scope)
        require(scope["destinations"] == destinations, "Approved provider destinations differ from the pilot plan.")
    require(data["sources"]["S"]["chat_id"] != data["sources"]["L"]["chat_id"], "Use two dedicated saved chats.")
    require(data["sources"]["S"]["url"] != data["sources"]["L"]["url"], "Use two distinct approved PRs.")
    fields(data["providers"], "A", "B", "C")
    for key, limit in (("A", 8), ("B", 3), ("C", 2)):
        validate_route(key, data["providers"][key], limit, current)
    require(sum(p["allocation_usd_micros"] for p in data["providers"].values()) <= pilot["usd_ceiling_micros"],
            "Provider allocations exceed the pilot USD ceiling.")
    diagnostic = data["diagnostic"]
    if diagnostic is not None:
        fields(diagnostic, "authorized", "approval_reference", "usd_ceiling_micros", "route")
        require(diagnostic["authorized"] is True and text(diagnostic["approval_reference"])
                and count(diagnostic["usd_ceiling_micros"]), "Separate BILL-01 authorization is required.")
        validate_route("G", diagnostic["route"], 1, current)
        require(diagnostic["route"]["allocation_usd_micros"] <= diagnostic["usd_ceiling_micros"],
                "Diagnostic allocation exceeds its separate ceiling.")


def safe_path(path):
    require(path.absolute() == path.resolve() and not path.is_symlink(), "The protected lab path is redirected.")
    return path


def load(root, current):
    try:
        raw = safe_path(root / "approval.json").read_bytes()
        data = json.loads(raw)
        require(isinstance(data, dict) and data.get("authorized") is True, "Live execution is UNAPPROVED.")
        require(raw == encode(data) + b"\n", "Approval JSON is not canonical.")
        key = safe_path(root / "authority.pub").read_bytes()
        signature = safe_path(root / "approval.sig").read_bytes()
        Ed25519PublicKey.from_public_bytes(key).verify(signature, raw)
        validate(data, safe_path(root / "APPROVAL.md").read_bytes(), current)
        return data, sha256(raw).hexdigest()
    except Blocked:
        raise
    except Exception:
        raise Blocked("Signed approval is missing, invalid or incomplete.") from None


class Ledger:
    """A single Windows-user ledger. A missing database after enrollment blocks."""

    def __init__(self, root: Path, clock=now_utc):
        self.root = safe_path(root)
        self.clock = clock
        self.data, self.identity = load(self.root, clock())
        self.database = safe_path(root / "pilot.sqlite3")
        self.anchor = safe_path(root / "pilot.anchor")

    def check(self):
        _, identity = load(self.root, self.clock())
        require(identity == self.identity, "Approval revision changed during the pilot.")

    def enroll(self):
        from app.device_key import dpapi
        self.check()
        require(not self.database.exists(), "An existing ledger cannot be re-enrolled.")
        key = secrets.token_bytes(32)
        with self.anchor.open("xb") as file:
            file.write(dpapi(key, decrypt=False))
            file.flush()
            import os
            os.fsync(file.fileno())
        with self.database.open("xb"):
            pass
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("CREATE TABLE pilot (id INTEGER PRIMARY KEY CHECK(id=1), value BLOB NOT NULL, mac TEXT NOT NULL)")
            self._save(db, key, {"approval": self.identity, "attempts": {}, "milestones": [], "stopped": False},
                       initial=True)

    def _save(self, db, key, state, *, initial=False):
        payload = encode(state)
        mac = hmac.new(key, payload, sha256).hexdigest()
        db.execute(f"{'INSERT' if initial else 'REPLACE'} INTO pilot VALUES (1, ?, ?)", (payload, mac))

    @contextmanager
    def transaction(self, *, admitting=True):
        from app.device_key import dpapi
        if admitting:
            self.check()
        require(self.anchor.is_file() and self.database.is_file(), "Protected ledger is missing or was never enrolled.")
        key = dpapi(safe_path(self.anchor).read_bytes(), decrypt=True)
        require(len(key) == 32, "Protected ledger identity is invalid.")
        uri = safe_path(self.database).as_uri() + "?mode=rw"
        with closing(sqlite3.connect(uri, uri=True, timeout=10)) as db, db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            if admitting:
                self.check()
            row = db.execute("SELECT value, mac FROM pilot WHERE id=1").fetchone()
            require(row and hmac.compare_digest(row[1], hmac.new(key, row[0], sha256).hexdigest()),
                    "Protected ledger failed integrity verification.")
            state = json.loads(row[0])
            require(state["approval"] == self.identity, "Ledger belongs to another approval.")
            yield db, key, state

    def reserve(self, slot):
        diagnostic = slot == "G"
        name = "G" if diagnostic else SLOTS.get(slot)
        require(name is not None and (not diagnostic or self.data["diagnostic"] is not None),
                "This inference slot is outside the approved schedule.")
        route = self.data["diagnostic"]["route"] if diagnostic else self.data["providers"][name]
        price = reservation_cost(route)
        with self.transaction() as (db, key, state):
            attempts = state["attempts"]
            require(not state["stopped"] and slot not in attempts, "The pilot stopped or this slot was already reserved.")
            if not diagnostic:
                scenario = slot[0]
                require(sum(k != "G" for k in attempts) < 13, "The 13-attempt allowance is exhausted.")
                require(sum(k[0] == scenario for k in attempts) < self.data["pilot"]["scenario_attempts"][scenario],
                        "Scenario allowance is exhausted.")
                expected = "returned" if scenario == "P" else "validated"
                require(all(attempts.get(k, {}).get("status") == expected for k in PREDECESSORS.get(slot, ())),
                        "A preceding stage lacks a successful check or a validated checkpoint.")
                self.require_milestones(state, {"P": "P", "S": "S", "L": "L-resume" if slot == "L:synthesis"
                                              else "L-pause"}[scenario])
            limit = self.data["diagnostic"] if diagnostic else self.data["pilot"]
            group = [entry for k, entry in attempts.items() if (k == "G") == diagnostic]
            routes = [entry for entry in group if entry["route"] == name]
            require(len(routes) < route["attempts"] and len(routes) < route["quota"]["remaining_attempts"],
                    "Provider attempt or quota allowance is exhausted.")
            require(sum(e["reserved_usd_micros"] for e in group) + price <= limit["usd_ceiling_micros"]
                    and sum(e["reserved_usd_micros"] for e in routes) + price <= route["allocation_usd_micros"],
                    "The remaining USD allocation cannot cover another call.")
            attempts[slot] = {"route": name, "reserved_usd_micros": price, "status": "unknown", "usage": {},
                              "coverage": "unknown", "known_estimate_usd_micros": None, "at": self.clock().isoformat()}
            self._save(db, key, state)

    def finish(self, slot, measured, status):
        # An already-reserved request can report usage after the grant expires.
        # This updates its receipt only. It cannot authorize another dispatch.
        with self.transaction(admitting=False) as (db, key, state):
            entry = state["attempts"][slot]
            require(entry["status"] == "unknown" and status in {"returned", "failed", "cancelled"},
                    "The inference receipt is already finalized or invalid.")
            route = self.data["diagnostic"]["route"] if slot == "G" else self.data["providers"][entry["route"]]
            known = {k: measured[k] for k in COUNTERS if count(measured.get(k), 0)}
            complete = {"input_tokens", "output_tokens"} <= known.keys() and not measured.get("_incomplete")
            price = route["pricing"]
            estimate = None
            if complete and price:
                total = sum(price["rates_usd_micros_per_million"][k] * v for k, v in known.items())
                estimate = (total + 999_999) // 1_000_000
            entry.update(status=status, usage=known, known_estimate_usd_micros=estimate,
                         coverage="reported" if complete else "partial" if known else "unknown")
            if route["pricing"] and any(v > route["pricing"]["token_bounds"][k] for k, v in known.items()):
                state["stopped"] = True
            self._save(db, key, state)

    def confirm_checkpoint(self, slot):
        require(slot in SLOTS and slot.startswith(("S:", "L:")), "This slot cannot record a review checkpoint.")
        with self.transaction() as (db, key, state):
            entry = state["attempts"].get(slot, {})
            require(entry.get("status") == "returned", "A returned inference receipt is required for a checkpoint.")
            entry["status"] = "validated"
            self._save(db, key, state)

    def record_monthly_budget(self, measured):
        failure = None
        with self.transaction() as (db, key, state):
            self.require_milestones(state, "M")
            try:
                receipt = monthly_receipt(measured, self.clock())
            except Blocked as exc:
                failure, receipt = exc, None
            state["monthly_budget_receipt"] = receipt
            self._save(db, key, state)
        if failure:
            raise failure
        return receipt

    def inspect(self):
        with self.transaction() as (_, _, state):
            return state

    def require_milestones(self, state, action):
        required = {
            "P": {"E:S", "E:L"}, "S": {"E:S", "E:L"},
            "M": {"S:complete"}, "L-pause": {"S:complete"}, "L-resume": {"S:complete", "L:paused"},
        }.get(action, set())
        require(not state["stopped"] and required <= set(state["milestones"]),
                "A prerequisite or exposure check has blocked this operation.")
        if action in {"L-pause", "L-resume"}:
            try:
                monthly_receipt(state.get("monthly_budget_receipt"), self.clock())
            except Blocked as exc:
                raise Blocked("A verified current-month M receipt is required for the large review.") from exc
        if action == "S":
            require(all(state["attempts"].get(k, {}).get("status") == "returned" for k in ("P:A", "P:B", "P:C")),
                    "The three exact profile checks must succeed before the small review.")

    def admit(self, action, subject):
        state = self.inspect()
        self.require_milestones(state, action)
        slot = f"P:{subject}" if action == "P" else "G" if action == "G" else None
        require(slot not in state["attempts"], "This slot was already reserved.")
        require(action != "G" or self.data["diagnostic"] is not None, "Separate BILL-01 approval is required.")
        require(action != "L-pause" or "L:paused" not in state["milestones"], "Resume the already paused large review.")

    def mark(self, milestone):
        require(milestone in {"E:S", "E:L"} or milestone in MILESTONE_STAGES, "Unrecognized pilot milestone.")
        with self.transaction() as (db, key, state):
            if milestone in MILESTONE_STAGES:
                prefix, amount = MILESTONE_STAGES[milestone]
                stages = [e for k, e in state["attempts"].items() if k.startswith(prefix)]
                require(len(stages) == amount and all(e["status"] == "validated" for e in stages),
                        "The observed stage receipts differ from the approved sequence.")
            if milestone not in state["milestones"]:
                state["milestones"].append(milestone)
                self._save(db, key, state)
