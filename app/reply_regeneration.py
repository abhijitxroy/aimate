"""Generate a separate, read-only answer using a saved turn as its input."""
import base64
import errno
import hashlib
import json
import os
import re
import time

from cryptography.fernet import InvalidToken
from fastapi import HTTPException

from app.connectors import scrub
from app.documents import MANIFEST_PREFIX
from app.history_budget import readable_messages


def enabled():
    return os.environ.get("AIMATE_REPLY_REGENERATION_ENABLED") != "0"


REPLAY_KEY = "_reply_input"


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def public_usage(raw):
    if not raw:
        return None
    usage = json.loads(raw)
    usage.pop(REPLAY_KEY, None)
    return usage


class Capture:
    """Bind the admitted input to the same transaction as its saved turn."""

    def __init__(self, store, cid, config, prompt, manifest, documents, cards, image_cards, images, display_question):
        self.store = store
        hashes = {digest(cid + "\0" + item["name"] + "\0" + item["text"])[:32]: digest(item["text"])
                  for item in documents}
        self.replay = {"prompt": scrub(prompt, config), "manifest": scrub(manifest, config),
                       "documents": hashes, "images": [digest(block["source"]["data"]) for block in images]}
        self.previews = [{**card, "edit_data": block["source"]["data"]} for card, block in zip(image_cards, images)]
        attachments = cards + [{k: v for k, v in card.items() if k != "preview"} for card in image_cards]
        self.presentation = {"attachments": scrub(attachments, config), "display_question": scrub(display_question, config)} if attachments else {}

    def save_turn(self, cid, messages, metadata=None, **kwargs):
        self.store.save_turn(cid, messages, {**(metadata or {}), **self.presentation, REPLAY_KEY: self.replay},
                             previews=self.previews, **kwargs)

    def __getattr__(self, name):
        return getattr(self.store, name)


class Regeneration:
    def __init__(self, store, cid, request):
        if (not isinstance(request, dict) or request.keys() != {"turn_id", "id"}
                or type(request["turn_id"]) is not int or request["turn_id"] < 1
                or not isinstance(request["id"], str) or not re.fullmatch(r"[0-9a-f]{32}", request["id"])):
            raise ValueError("Choose a saved reply and a valid regeneration request ID.")
        self.store, self.cid, self.turn, self.ident = store, cid, request["turn_id"], request["id"]
        rows = store.rows("SELECT t.messages,u.metadata,p.encrypted FROM turns t "
                          "LEFT JOIN turn_usage u ON u.turn=t.id LEFT JOIN attachment_previews p ON p.turn=t.id "
                          "WHERE t.conversation=? AND t.id=?", (cid, self.turn))
        if not rows:
            raise HTTPException(404, "Reply not found in this chat.")
        row = rows[0]
        messages = json.loads(row["messages"])
        metadata = json.loads(row["metadata"]) if row["metadata"] else {}
        self.original_messages = row["messages"]
        self.lock_file = None
        if metadata.get("mode") == "final-review" or metadata.get("final_review"):
            raise HTTPException(409, "Use Final Review to run the reviewer panel again.")
        visible = readable_messages(messages)
        if not any(message["role"] == "assistant" for message in visible):
            raise HTTPException(409, "This turn has no saved reply to regenerate.")
        self.binding = metadata.get(REPLAY_KEY)
        self.documents, self.images = {}, []
        if self.binding is None:
            raise HTTPException(409, "This older reply has no verified replay input. Send the original question and any files again.")
        self.load_inputs(self.binding, row["encrypted"])
        if not self.prompt:
            raise HTTPException(409, "The original question is unavailable.")
        self.call_index = 0
        self.candidate = None

    def load_inputs(self, binding, encrypted):
        try:
            prompt, manifest, documents, images = (binding[k] for k in ("prompt", "manifest", "documents", "images"))
            ids = [entry["id"] for entry in manifest]
            if not isinstance(prompt, str) or len(ids) != len(set(ids)) or set(ids) != set(documents):
                raise ValueError("Inconsistent replay input")
            for ident in ids:
                rows = self.store.rows("SELECT encrypted FROM documents WHERE id=? AND conversation=?", (ident, self.cid))
                if not rows:
                    raise ValueError("Missing document")
                text = self.store.cipher.decrypt(rows[0]["encrypted"].encode()).decode()
                if digest(text) != documents[ident]:
                    raise ValueError("Document content changed")
                self.documents[ident] = text
            previews = json.loads(self.store.cipher.decrypt(encrypted.encode())) if encrypted else []
            if len(previews) != len(images):
                raise ValueError("Missing image data")
            for card, checksum in zip(previews, images):
                data = card["edit_data"]
                if digest(data) != checksum or not base64.b64decode(data, validate=True):
                    raise ValueError("Image content changed")
                self.images.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": data}})
        except (KeyError, TypeError, ValueError, AttributeError, InvalidToken):
            raise HTTPException(409, "An original attachment is missing or no longer matches the saved reply.") from None
        self.prompt = prompt
        self.question = prompt + (MANIFEST_PREFIX + json.dumps(manifest, ensure_ascii=False) if manifest else "")

    def usage_call_id(self):
        self.call_index += 1
        return digest(f"regeneration:{self.cid}:{self.turn}:{self.ident}:{self.call_index}")[:32]

    def update(self, state, *, claim=False):
        # Read/modify the latest metadata under a write lock so feedback or
        # another process cannot lose an attempt or dispatch the same ID twice.
        with self.store.lock, self.store.db as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT u.metadata,t.messages FROM turns t LEFT JOIN turn_usage u ON u.turn=t.id "
                             "WHERE t.conversation=? AND t.id=?", (self.cid, self.turn)).fetchone()
            if row is None or row[1] != self.original_messages:
                if claim:
                    raise HTTPException(409, "The original reply changed. Refresh this chat.")
                return False
            metadata = json.loads(row[0]) if row[0] else {}
            if metadata.get(REPLAY_KEY) != self.binding:
                if claim:
                    raise HTTPException(409, "The saved replay input changed. Refresh this chat.")
                return False
            attempts = metadata.setdefault("regenerations", {})
            if claim and self.ident in attempts:
                raise HTTPException(409, "This regeneration was already submitted. Open the saved reply to see its status.")
            if not claim and self.ident not in attempts:
                return False
            attempts[self.ident] = {**attempts.get(self.ident, {}), **state}
            db.execute("INSERT OR REPLACE INTO turn_usage VALUES (?,?)", (self.turn, json.dumps(metadata)))
            return True

    def claim(self):
        directory = self.store.directory / "reply-regeneration-locks"
        directory.mkdir(exist_ok=True)
        self.lock_file = (directory / self.cid).open("a+b")
        self.lock_file.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self.lock_file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno not in {errno.EACCES, errno.EAGAIN, errno.EDEADLK}:
                raise
            raise HTTPException(409, "A reply is already regenerating in this chat.") from None
        self.update({"status": "interrupted", "created": time.time()}, claim=True)

    def close(self):
        if self.lock_file is not None:
            self.lock_file.close()

    def config(self):
        return {**self.store.config(), "allow_writes": False, "_regeneration": True}

    def history(self, cid):
        return readable_messages(self.store.history(cid, before=self.turn))

    def save_turn(self, cid, messages, metadata=None):
        text = "\n\n".join(m["content"] for m in readable_messages(messages) if m["role"] == "assistant")
        self.candidate = {"text": text, "usage": metadata or {}}

    def finish(self):
        if (not self.candidate or not self.candidate["text"].strip()
                or self.candidate["usage"].get("completion")):
            self.update({"status": "failed"})
            return False
        return self.update({"status": "saved", **self.candidate})

    def __getattr__(self, name):
        return getattr(self.store, name)
