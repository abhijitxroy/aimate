"""Encrypted, commit-pinned source progress for interrupted Final Reviews."""
import hashlib
import json
import os
import re
import time

import httpx
from cryptography.fernet import InvalidToken

from app.connectors import scrub

RETENTION = 24 * 60 * 60
MAX_SAVED_BYTES = 3_000_000


def install(store):
    store.db.execute("""CREATE TABLE IF NOT EXISTS final_review_sources (
        conversation TEXT NOT NULL, scope TEXT NOT NULL, source TEXT NOT NULL,
        encrypted TEXT NOT NULL, updated REAL NOT NULL, PRIMARY KEY (conversation, scope, source))""")
    store.db.execute("CREATE INDEX IF NOT EXISTS final_review_source_expiry ON final_review_sources(updated)")


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


class SourceCheckpoint:
    @classmethod
    def for_review(cls, store, cid, reader, check):
        if store is None or cid is None or os.environ.get("AIMATE_FINAL_REVIEW_RESUME_ENABLED") == "0":
            return None
        if store.config().get("_private"):
            return None
        check()
        # A fresh manifest controls membership. A head move can still retain an
        # unchanged base source at the same exact commit and path.
        scope = fingerprint([reader.pull[:2],
                             store.connection_fingerprint(reader.services.config, "github")])
        return cls(store, cid, scope, reader.services, check)

    def __init__(self, store, cid, scope, services, check):
        self.store, self.cid, self.scope, self.services = store, cid, scope, services
        self.check = check
        self.revision = self.conversation_revision()
        self.contents_access = {}
        store.execute("DELETE FROM final_review_sources WHERE updated<=?", (time.time() - RETENTION,))

    def conversation_revision(self):
        rows = self.store.rows("""SELECT (SELECT max(id) FROM conversation_revisions
            WHERE conversation=conversations.id) AS revision FROM conversations WHERE id=?""", (self.cid,))
        if not rows:
            raise ValueError("Conversation not found")
        return rows[0]["revision"]

    def saved(self, source):
        rows = self.store.rows("""SELECT encrypted FROM final_review_sources
            WHERE conversation=? AND scope=? AND source=? AND updated>?""",
            (self.cid, self.scope, source, time.time() - RETENTION))
        if not rows:
            return None
        try:
            binding, text, sha, checksum, through = json.loads(
                self.store.cipher.decrypt(rows[0]["encrypted"].encode()))
            if binding != [self.cid, self.scope, source] or not re.fullmatch(r"[0-9a-f]{40}", sha):
                return None
            raw = text.encode("utf-8")
            if (type(through) is not int or not 0 <= through <= len(text) or len(raw) > 1_400_000
                    or b"\0" in raw or hashlib.sha256(raw).hexdigest() != checksum
                    or hashlib.sha1(f"blob {len(raw)}\0".encode() + raw, usedforsecurity=False).hexdigest() != sha):
                return None
        except (InvalidToken, AttributeError, TypeError, ValueError):
            return None
        return text, sha, checksum, through

    async def load(self, key):
        value = self.saved(fingerprint(key))
        if value is None:
            return None
        repo, _, commit = key
        revision = (repo, commit)
        if revision not in self.contents_access:
            self.check()
            try:
                # Git database commits require repository Contents permission.
                data = await self.services.request("github", "GET", f"/repos/{repo}/git/commits/{commit}")
                allowed = isinstance(data, dict) and data.get("sha") == commit
            except (ValueError, httpx.HTTPError):
                allowed = False
            self.check()
            self.contents_access[revision] = allowed
        return value if self.contents_access[revision] else None

    def save(self, key, value, through):
        source = fingerprint(key)
        if scrub(value["text"], self.services.config) != value["text"]:
            return
        raw = value["text"].encode()
        blob = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw, usedforsecurity=False).hexdigest()
        if blob != value["blob_sha"]:
            # The normal reader may still deliver this response, but it cannot
            # establish a verified immutable checkpoint.
            return
        content = value["text"], blob, hashlib.sha256(raw).hexdigest()
        with self.store.lock, self.store.db:
            self.store.db.execute("BEGIN IMMEDIATE")
            self.check()
            if self.conversation_revision() != self.revision:
                raise ValueError("The chat changed during collection. Retry the Final Review.")
            previous = self.saved(source)
            if previous and previous[:3] != content:
                raise ValueError("GitHub returned conflicting text for a pinned source. Retry against a verified PR revision.")
            if previous and previous[3] >= through:
                return
            encrypted = self.store.cipher.encrypt(json.dumps(
                [[self.cid, self.scope, source], *content, through], ensure_ascii=False).encode()).decode()
            used = self.store.db.execute("""SELECT coalesce(sum(length(encrypted)),0) FROM final_review_sources
                WHERE conversation=? AND NOT (scope=? AND source=?)""", (self.cid, self.scope, source)).fetchone()[0]
            if used + len(encrypted) <= MAX_SAVED_BYTES:
                self.store.db.execute("INSERT OR REPLACE INTO final_review_sources VALUES (?,?,?,?,?)",
                                      (self.cid, self.scope, source, encrypted, time.time()))
