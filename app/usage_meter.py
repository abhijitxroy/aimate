"""Account for model requests, including interrupted calls, without storing prompts."""
import time
import secrets
from types import SimpleNamespace
from app.usage import record, enforce_budget
from app.usage_fields import counter, raw


class UnfinishedResponse(ValueError):
    """A provider terminal error with optional metering data, no response text."""

    def __init__(self, message, usage=None):
        super().__init__(message)
        self.usage = raw(usage)


class Call:
    def __init__(self, store, config, model, origin):
        self.store, self.config, self.model, self.origin = store, config, model, origin
        self.replay = "_regeneration" in config
        self.ident = store.usage_call_id() if self.replay else secrets.token_hex(16)
        self.reported = False

    def __enter__(self):
        if self.config.get("ai",{}).get("provider")!="ollama":
            enforce_budget(self.store)
        self.store.execute("INSERT INTO usage_calls VALUES (?,?,?,?,?)",
                           (self.ident, time.time(), self.model, self.origin, "incomplete"))
        return self

    def complete(self, response):
        if self.replay:
            self.complete_replay(response)
            return
        incoming = response.get("usage") if isinstance(response, dict) else getattr(response, "usage", None)
        incoming = raw(incoming)
        model = response.get("model") if isinstance(response, dict) else getattr(response, "model", None)
        model = model or self.model
        with self.store.lock, self.store.db as db:
            db.execute("BEGIN IMMEDIATE")
            reservation = db.execute("SELECT status FROM usage_calls WHERE id=?", (self.ident,)).fetchone()
            if reservation is None:
                raise RuntimeError("Usage reservation is unavailable.")
            reported = reservation[0] == "reported"
            if not reported:
                reported = record(SimpleNamespace(execute=db.execute), self.config, model, incoming, self.origin)
                status = "reported" if reported else "usage unavailable"
                db.execute("UPDATE usage_calls SET status=?, model=? WHERE id=?", (status, model, self.ident))
        self.reported = reported

    def complete_replay(self, response):
        incoming = response.get("usage") if isinstance(response, dict) else getattr(response, "usage", None)
        if incoming is None:
            return
        if hasattr(incoming, "model_dump"):
            incoming = incoming.model_dump(exclude_unset=True)
        elif not isinstance(incoming, dict):
            incoming = vars(incoming) if hasattr(incoming, "__dict__") else {}
        model = (response.get("model") if isinstance(response, dict) else getattr(response, "model", None)) or self.model
        # The dispatch reservation and its ledger transaction share a durable
        # call ID. A failed transaction leaves the call visible as unknown.
        with self.store.lock, self.store.db as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT status FROM usage_calls WHERE id=?", (self.ident,)).fetchone()
            if row is None:
                raise RuntimeError("Regeneration usage reservation is unavailable.")
            if row[0] == "reported":
                self.reported = True
                return
            previous = db.total_changes
            result = record(SimpleNamespace(execute=db.execute), self.config, model, incoming, self.origin)
            self.reported = result if result is not None else db.total_changes > previous
            db.execute("UPDATE usage_calls SET status=?, model=? WHERE id=?",
                       ("reported" if self.reported else "usage unavailable", model, self.ident))

    def __exit__(self, kind, value, traceback):
        if isinstance(value, UnfinishedResponse) and value.usage and not self.reported:
            self.complete({"usage": value.usage})
        if kind and not self.reported:
            self.store.execute("UPDATE usage_calls SET status='failed / usage unavailable' WHERE id=? AND status!='reported'", (self.ident,))


class MeteredClient:
    def __init__(self, client, store, config, origin):
        self.client, self.store, self.config, self.origin = client, store, config, origin
        self.messages = self

    async def create(self, **args):
        with Call(self.store, self.config, args["model"], self.origin) as call:
            response = await self.client.messages.create(**args)
            call.complete(response)
            return response

    def stream(self, **args):
        return MeteredStream(self, args)

    async def close(self):
        await self.client.close()


class MeteredStream:
    def __init__(self, owner, args):
        self.owner, self.args = owner, args

    async def __aenter__(self):
        self.call = Call(self.owner.store, self.owner.config, self.args["model"], self.owner.origin)
        self.call.__enter__()
        try:
            self.context = self.owner.client.messages.stream(**self.args)
            self.stream = await self.context.__aenter__()
            return self
        except BaseException as exc:
            self.call.__exit__(type(exc), exc, exc.__traceback__)
            raise

    @property
    def text_stream(self):
        return self.stream.text_stream

    async def get_final_message(self):
        response = await self.stream.get_final_message()
        self.call.complete(response)
        return response

    async def __aexit__(self, kind, value, traceback):
        try:
            if kind and not self.call.reported and hasattr(self.stream,"usage_snapshot"):
                reported=self.stream.usage_snapshot()
                if reported is not None:self.call.complete(reported)
            return await self.context.__aexit__(kind, value, traceback)
        finally:
            self.call.__exit__(kind, value, traceback)


async def responses(store, config, origin, source, connection, payload, **kwargs):
    with Call(store, config, payload["model"], origin) as call:
        retain_progress = config.get("ai", {}).get("provider") == "bedrock-openai"
        observed = None
        try:
            async for event in source(connection, payload, **kwargs):
                kind, response = event["type"], event.get("response")
                if kind == "response.completed":
                    call.complete(response)
                    if observed is not None and not call.reported:
                        call.complete(observed)
                elif retain_progress and kind in {"response.created", "response.in_progress"} and isinstance(response, dict):
                    incoming = raw(response.get("usage"))
                    details = incoming.get("input_tokens_details")
                    if (any(counter(incoming.get(key)) for key in ("input_tokens", "output_tokens"))
                            or isinstance(details, dict) and counter(details.get("cached_tokens"))):
                        observed = {"usage": incoming, "model": payload["model"]}
                yield event
        except BaseException as exc:
            # A terminal error's counters supersede a progress snapshot. If
            # no terminal usage was supplied, keep the last full wire snapshot.
            if isinstance(exc, UnfinishedResponse) and exc.usage:
                call.complete({"usage": exc.usage})
            if observed is not None and not call.reported:
                call.complete(observed)
            raise
