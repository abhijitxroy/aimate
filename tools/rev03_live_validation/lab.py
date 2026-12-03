"""Run only the fixed, approved REV-03 validation sequence. No web server."""
import argparse
import asyncio
import inspect
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from contextlib import aclosing
from hashlib import sha256
from urllib.parse import quote
from unittest.mock import patch

from tools.rev03_live_validation.approval import Blocked, Ledger, digest, encode, require, source_map

ROOT = Path(__file__).resolve().parents[2]


class Pause(BaseException):
    """Leave the checkpoint intact before synthesis without reserving a slot."""


def observe_monthly_budget(ledger, store):
    from app.database import driver
    from app.usage import monthly
    try:
        measured = monthly(store)
    except (driver.Error, ValueError, TypeError, KeyError, OSError):
        measured = None
    try:
        receipt = ledger.record_monthly_budget(measured)
    except Blocked as exc:
        print(json.dumps({"scenario": "M", "status": "NOT VERIFIED", "reason": str(exc)}))
        return False
    print(json.dumps({"scenario": "M", "status": "VERIFIED", "receipt": receipt}))
    return True


def protected_root():
    require(os.name == "nt", "The controlled lab requires Windows and a DPAPI-protected ledger.")
    # SHGetKnownFolderPath is unnecessary here. CSIDL_LOCAL_APPDATA retrieves the
    # OS account location without accepting an environment or CLI path override.
    import ctypes
    path = ctypes.create_unicode_buffer(32768)
    result = ctypes.windll.shell32.SHGetFolderPathW(None, 0x001c, None, 0, path)
    require(result == 0 and bool(path.value), "Unable to locate the account's protected lab directory.")
    return Path(path.value) / "AiMate-REV03-Approval"


def checkout(ledger):
    command = ["git", "--no-optional-locks", "-C", str(ROOT)]
    environment = {key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")}
    head = subprocess.check_output([*command, "rev-parse", "HEAD"], text=True, env=environment).strip()
    changes = subprocess.check_output([*command, "status", "--porcelain", "--untracked-files=all"],
                                      text=True, env=environment)
    require(head == ledger.data["checkout_commit"] and not changes, "Use the signed, clean combined checkout.")
    # The SDKs may honor endpoint or proxy environment overrides. Trust roots,
    # proxies and endpoint overrides must be reviewed outside this command.
    require(not any(key.upper() in {"AWS_ENDPOINT_URL", "AWS_ENDPOINT_URL_BEDROCK", "AWS_ENDPOINT_URL_BEDROCK_RUNTIME",
                                   "AWS_CA_BUNDLE", "SSL_CERT_FILE", "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE",
                                   "CURL_CA_BUNDLE", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "AWS_BEARER_TOKEN_BEDROCK"}
                    or key.upper().startswith(("ANTHROPIC_BASE_URL", "AWS_ENDPOINT_URL_"))
                    for key, value in os.environ.items() if value), "Transport overrides are unsupported in the controlled lab.")


def verify_config(profile, route, chatgpt):
    ai = profile["ai"]
    provider, region, model = ai["provider"], route["region"], ai["model"]
    require(provider == route["provider"] and profile["id"] == route["profile_id"] and model == route["model"]
            and profile["name"] == route["account_alias"]
            and profile["scope"] == "non-intel", "Active provider, profile, model or data scope differs from approval.")
    account = None
    if provider == "chatgpt":
        from app.chatgpt import RESOURCE
        status = chatgpt.status()
        account = ai.get("account")
        require(account and status["active"] == account and status["plan_enabled"] and region == "global",
                "The approved ChatGPT account or plan permission is unavailable.")
        endpoint = RESOURCE + "/responses"
    elif provider == "gemini":
        from app.gemini_vertex import validate
        active = dict(ai)
        validate(active)
        creds = json.loads(active["gcp_credentials"])
        account = [active.get("gcp_project") or creds["project_id"], creds["client_email"]]
        require(active["gcp_location"] == region, "The active Vertex region differs from approval.")
        host = "aiplatform.googleapis.com" if region == "global" else region + "-aiplatform.googleapis.com"
        endpoint = (f"https://{host}/v1/projects/{account[0]}/locations/{region}/publishers/google/models/"
                    f"{model}:generateContent")
    else:
        active = dict(ai)
        if provider == "bedrock-openai":
            from app.bedrock_gpt import validate
            validate(active)
        require(active.get("region") == region and active.get("bedrock_auth", "bearer") == "bearer"
                and bool(active.get("api_key")), "Use the exact approved Bedrock region and explicit bearer credential.")
        surface = active.get("bedrock_endpoint", "runtime")
        require(surface in {"runtime", "mantle"}, "This Bedrock endpoint is unsupported.")
        endpoint = (f"https://bedrock-mantle.{region}.api.aws/anthropic" if surface == "mantle"
                    else f"https://bedrock-runtime.{region}.amazonaws.com")
        if provider == "bedrock-openai":
            endpoint += "/openai/v1/responses"
    require(endpoint == route["endpoint"] and digest([profile["id"], profile["scope"], ai, account,
                                                       route["account_alias"], route["owner"]]) == route["binding_sha256"],
            "Active endpoint or credential binding differs from approval.")


def verify_packet(scope, packet, batches, scenario):
    from app.final_review_batches import encode as packet_encode
    payload = {key: value for key, value in packet.items() if key != "hash"}
    snapshot = sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    require(packet["repo"] == scope["repo"] and packet["pull"] == scope["pull"]
            and {k: packet[k] for k in scope["manifest"]} == scope["manifest"]
            and source_map(packet["sources"]) == scope["sources"]
            and packet["coverage"]["complete_pr_read"] is True
            and len(packet_encode(packet)) <= scope["max_packet_bytes"]
            and packet["hash"] == scope["snapshot_sha256"] == snapshot
            and len(batches) == (0 if scenario == "S" else 2),
            "The pinned snapshot, blobs, coverage, size or batch plan differs from approval.")


def review_slot(scenario, name, prompt, origin):
    if origin == "Final PR review · cross-batch synthesis":
        return f"{scenario}:synthesis"
    data = json.loads(prompt)
    batch = (data["evidence"].get("batch") or {}).get("id")
    lead = origin == "Final PR review · lead comparison"
    require(lead or origin == "Final PR review", "An unapproved review operation was requested.")
    if scenario == "S":
        require(batch is None, "The small review unexpectedly has batches.")
        return "S:lead" if lead else f"S:review:{name}"
    require(type(batch) is int and batch in (1, 2), "The batch is outside the approved plan.")
    return f"L:lead:{batch}" if lead else f"L:review:{batch}:{name}"


async def metered(ledger, slot, route, call, store, profile, prompt, system, client_factory, chatgpt, check, **kwargs):
    from app.chat_limits import cap_output
    from tools.rev03_live_validation.approval import SLOTS
    require((slot == "G" and route["provider"] == "bedrock-openai") or
            (slot in SLOTS and ledger.data["providers"][SLOTS[slot]] == route), "Provider allocation differs from the stage.")
    verify_config(profile, route, chatgpt)
    require(len(prompt.encode()) + len(system.encode()) <= route["max_input_bytes"], "Approved input envelope exceeded.")
    if route["max_output_tokens"] is not None:
        require(cap_output(store.config(), kwargs.get("max_tokens", 8192)) <= route["max_output_tokens"],
                "Approved output envelope exceeded.")
    before = kwargs.pop("before_dispatch", None)
    usage_callback = kwargs.pop("on_usage", None)
    reserved = False
    usage = {}
    status = "failed"

    def reserve(db):
        nonlocal reserved
        check()
        verify_config(profile, route, chatgpt)
        if before:
            before(db)  # Keep the native 57-dispatch guard inside its usage transaction.
        ledger.reserve(slot)
        reserved = True

    def record(receipt, model, counters, provider):
        nonlocal usage
        from app.usage import normalize_tokens
        require((model, provider) == (route["model"], route["provider"]), "Unexpected provider usage attribution.")
        usage = normalize_tokens(provider, counters)
        if usage_callback:
            usage_callback(receipt, model, counters, provider)

    async def bound_client(config):
        client = client_factory(config)
        if inspect.isawaitable(client):
            client = await client
        try:
            provider = route["provider"]
            if provider == "gemini":
                actual = client.url(route["model"])
            elif provider == "bedrock-openai":
                actual = client.url
            else:
                actual = str(client.base_url).rstrip("/")
            require(actual == route["endpoint"], "The provider client's resolved endpoint differs from approval.")
        except BaseException:
            await client.close()
            raise
        return client

    try:
        result = await call(store, profile, prompt, system, bound_client, chatgpt, check,
                            before_dispatch=reserve, on_usage=record, **kwargs)
        require(reserved, "The application did not run the dispatch reservation hook.")
        status = "returned"
        return result
    except asyncio.CancelledError:
        status = "cancelled"
        raise
    finally:
        if reserved:
            ledger.finish(slot, usage, status)


class Lab:
    def __init__(self, ledger, store, chatgpt):
        from app import final_review
        from app.final_review_calls import call
        from app.final_review_checkpoints import DispatchBudget, DISPATCH_LIMIT
        from app.final_review_panel import profiles, require_current_credentials
        from app.agent import ai_client
        from app.connectors import Services

        require(DISPATCH_LIMIT == 57 and callable(DispatchBudget.reserve) and hasattr(final_review, "read_manifest")
                and hasattr(final_review, "recheck_manifest") and {"before_dispatch", "on_usage"} <= inspect.signature(call).parameters.keys(),
                "This checkout lacks the required REV-03 and BILL-01 engine.")
        self.ledger, self.store, self.chatgpt = ledger, store, chatgpt
        self.review, self.call, self.profiles = final_review, call, profiles
        self.validate_credentials = require_current_credentials
        self.client, self.services = ai_client, Services
        self.initial = digest(store.config())

    def check(self):
        self.ledger.check()
        config = self.store.config()
        require(digest(config) == self.initial and not config.get("allow_writes") and not config.get("_private"),
                "The readonly, saved lab configuration changed.")

    def profile(self, name):
        route = (self.ledger.data["diagnostic"]["route"] if name == "G" else self.ledger.data["providers"][name])
        ident = route["profile_id"]
        profile = self.profiles(self.store).get(ident)
        require(profile is not None, "An approved saved profile is missing.")
        self.validate_credentials(self.store, profile)
        profile = {"id": ident, **profile}
        verify_config(profile, route, self.chatgpt)
        return route, profile

    def github(self, scope, config):
        self.check()
        gh = config.get("github", {})
        require(gh.get("url", "").rstrip("/") == scope["github_api"] and not gh.get("token") and gh.get("access") != "all"
                and scope["repo"] in {name.casefold() for name in gh.get("repos", [])},
                "The workspace GitHub host or repository allowlist differs from approval.")
        services = self.services(config)
        original = services.request
        prefix = f"/repos/{scope['repo']}"
        content = {f"{prefix}/contents/{quote(item['path'], safe='/')}" for item in scope["sources"]}
        commits = {item["commit"] for item in scope["sources"]}
        manifest = scope["manifest"]
        permitted = {f"{prefix}/pulls/{scope['pull']}", f"{prefix}/pulls/{scope['pull']}/files",
                     f"{prefix}/compare/{manifest['target_base']}...{manifest['head']}"}
        permitted.update(f"{prefix}/git/commits/{commit}" for commit in commits)

        async def request(service, method, path, **kwargs):
            self.check()
            require(service == "github" and method == "GET" and (path in permitted or path in content),
                    "This external operation is outside the approved GitHub reads.")
            if path in content:
                params = kwargs.get("params") or {}
                # ReviewReader encodes ref in the query argument, not in the path.
                require(any(path == f"{prefix}/contents/{quote(row['path'], safe='/')}" and
                            params.get("ref") == row["commit"] for row in scope["sources"]),
                        "An unapproved source revision was requested.")
            return await original(service, method, path, **kwargs)

        services.request = request
        services.close = services.aclose
        return services

    async def access(self, name):
        require(name in {"A", "B", "C", "G"} and (name != "G" or self.ledger.data["diagnostic"]),
                "This provider check has no approval.")
        self.check()
        route, profile = self.profile(name)
        await metered(self.ledger, "G" if name == "G" else f"P:{name}", route, self.call, self.store, profile,
                      "Reply with OK.", "Tool-free connection check only.", self.client, self.chatgpt, self.check,
                      max_tokens=256, origin="BILL-01 diagnostic" if name == "G" else "Final review access check")
        if name != "G":
            from app.final_review_panel import fingerprint, put_profile
            _, current = self.profile(name)
            require(current == profile, "The profile changed during the connection check.")
            value = {k: v for k, v in current.items() if k != "id"}
            value.update(verified=fingerprint(profile["ai"]), checked=time.time())
            put_profile(self.store, profile["id"], value)

    def scope(self, scenario):
        return self.ledger.data["sources"][scenario]

    async def manifest(self, scope, services, repo, pull, check):
        require((repo, pull) == (scope["repo"], scope["pull"]), "The PR is outside the signed approval.")
        reader, current = await self.review.read_manifest(services, repo, pull, check)
        require(current == scope["manifest"], "The approved head, base, merge base or changed files differ.")
        return reader, current

    async def evidence(self, scenario):
        scope = self.scope(scenario)
        config = self.store.config()
        from app.vault import redactions
        config["_vault_secrets"] = redactions(self.store)
        services = self.github(scope, config)
        try:
            state = await self.manifest(scope, services, scope["repo"], scope["pull"], self.check)
            batches = []
            packet = await self.review.collect(services, scope["repo"], scope["pull"], config,
                                               self.check, batches_out=batches, manifest_state=state)
            verify_packet(scope, packet, batches, scenario)
            self.ledger.mark(f"E:{scenario}")
        finally:
            await services.aclose()

    async def run_review(self, scenario, pause):
        from app.final_review_panel import selected_panel
        self.ledger.admit(("L-pause" if pause else "L-resume") if scenario == "L" else "S", None)
        scope = self.scope(scenario)
        frozen = {}
        first_batch_only = False
        pending_checkpoints = {}
        self.check()
        self.store.require_conversation(scope["chat_id"])
        require(not self.store.rows("SELECT id FROM turns WHERE conversation=?", (scope["chat_id"],)),
                "Use the dedicated, unused saved chat for this validation.")

        def check_saved_stages(count):
            chat = (scope["chat_id"],)
            saved = self.store.rows("SELECT call FROM final_review_calls WHERE conversation=?", chat)
            dispatch = self.store.rows("SELECT reservations FROM final_review_dispatch WHERE conversation=?", chat)
            require(len(saved) == count and [r["reservations"] for r in dispatch] == ([count] if count else []),
                    "The saved review does not match the required checkpoint state.")

        resuming = scenario == "L" and not pause
        check_saved_stages(6 if resuming else 0)
        routes = {name: self.profile(name) for name in scope["destinations"]}
        selected, lead = selected_panel(self.store, False)
        require({p["id"] for p in selected} == {p["id"] for _, p in routes.values()}
                and lead == routes["A"][1]["id"], "The saved panel or lead differs from approval.")
        by_profile = {profile["id"]: name for name, (_, profile) in routes.items()}
        read = self.review.read_manifest
        collect = self.review.collect
        access = self.review.check_pinned_access
        encode_review = self.review.encode
        evidence_error = self.review.EvidenceInvalid
        confirm_checkpoint = self.ledger.confirm_checkpoint

        class PilotCheckpoint(self.review.ReviewCheckpoint):
            def save(self, key, text):
                # The engine calls save only after successful report validation.
                slot = pending_checkpoints.pop(asyncio.current_task(), None)
                require(slot is not None, "A checkpoint has no matching pilot dispatch.")
                super().save(key, text)
                confirm_checkpoint(slot)

        def check():
            try:
                self.check()
                for name, value in routes.items():
                    require(self.profile(name) == value, "An approved provider configuration changed.")
            except Blocked as exc:
                raise evidence_error(str(exc)) from None

        async def pinned_manifest(services, repo, pull, recheck):
            require((repo, pull) == (scope["repo"], scope["pull"]), "The PR is outside the signed approval.")
            reader, state = await read(services, repo, pull, recheck)
            require(state == scope["manifest"], "The approved head, base, merge base or changed files differ.")
            return reader, state

        async def pinned_collect(*args, **kwargs):
            packet = await collect(*args, **kwargs)
            batches = kwargs["batches_out"]
            verify_packet(scope, packet, batches, scenario)
            frozen.update(packet=packet, batches=list(batches))
            if first_batch_only:
                del batches[1:]
            return packet

        def encode_prompt(value):
            # The batch-1 prompts and checkpoint identities must match the full
            # two-batch execution, even when the first pass only schedules batch 1.
            if first_batch_only and isinstance(value, dict):
                evidence = value.get("evidence")
                if isinstance(evidence, dict) and evidence.get("batch", {}).get("id") == 1:
                    value = {**value, "evidence": {**evidence, "batch_count": len(frozen["batches"])}}
            return encode_review(value)

        async def pinned_access(services, packet, recheck, commits, *, verify_pr=True):
            try:
                verify_packet(scope, packet, frozen["batches"], scenario)
                await pinned_manifest(services, scope["repo"], scope["pull"], recheck)
                await access(services, packet, recheck, commits, verify_pr=False)
            except ValueError as exc:
                if not isinstance(exc, Blocked):
                    raise evidence_error("The approved GitHub snapshot could not be reverified.") from None
                raise evidence_error(str(exc)) from None

        async def guarded_call(store, profile, prompt, system, client, chatgpt, recheck, **kwargs):
            recheck()
            task = asyncio.current_task()
            pending_checkpoints.pop(task, None)
            name = by_profile[profile["id"]]
            slot = review_slot(scenario, name, prompt, kwargs["origin"])
            if ":lead" in slot:
                reports = json.loads(prompt).get("independent_reports", [])
                if len(reports) != 2 or {report["id"] for report in reports} != by_profile.keys():
                    raise evidence_error("Both independent reports must validate before lead dispatch.")
            if pause and slot == "L:synthesis":
                raise Pause
            route = routes[name][0]
            try:
                result = await metered(self.ledger, slot, route, self.call, store, profile, prompt,
                                       system, client, chatgpt, recheck, **kwargs)
                pending_checkpoints[task] = slot
                return result
            except Blocked as exc:
                raise evidence_error(str(exc)) from None

        # These module-local bindings exist only in this one-operation process.
        # No app server, arbitrary question, configurable meter or other tool route.
        question = f"Review {scope['url']} using pinned source evidence. Cite exact changed-source lines and identify evidence gaps."
        async def run_pass():
            running = self.review.run(self.store, scope["chat_id"], question, client_factory=self.client,
                                      services_factory=lambda cfg: self.github(scope, cfg), chatgpt=self.chatgpt,
                                      access_check=check)
            async with aclosing(running):
                async for event in running:
                    if event["event"] == "done":
                        require(not pause, "The review did not reach the required synthesis hold.")
                        result = event.get("final_review", {}).get("execution", {})
                        require(result.get("complete") and result.get("durable_dispatch_budget"),
                                "The review did not complete with durable checkpoint protection.")
                        expected = {"S": (3, 0, 3), "L": (1, 6, 7)}[scenario]
                        require(tuple(result[k] for k in ("new_calls", "recovered_calls", "dispatch_reservations")) == expected,
                                "The review did not follow the approved dispatch and recovery sequence.")
                        self.ledger.mark(f"{scenario}:complete")
                        print(json.dumps({"scenario": scenario, "new": expected[0], "recovered": expected[1],
                                          "review_reservations": expected[2]}))

        with patch.multiple(self.review, read_manifest=pinned_manifest, collect=pinned_collect,
                            check_pinned_access=pinned_access, call=guarded_call, encode=encode_prompt,
                            ReviewCheckpoint=PilotCheckpoint):
            if scenario == "L" and pause:
                first_batch_only = True
                try:
                    await run_pass()
                except Pause:
                    check_saved_stages(3)
                first_batch_only = False
            await run_pass()


def main(argv=None):
    from tools.rev03_live_validation.approval import safe_path
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("action", choices=("enroll", "inspect", "E", "P", "S", "M", "L-pause", "L-resume", "G"))
    parser.add_argument("subject", nargs="?", choices=("S", "L", "A", "B", "C"))
    args = parser.parse_args(argv)
    if not ((args.action == "E" and args.subject in {"S", "L"}) or
            (args.action == "P" and args.subject in {"A", "B", "C"}) or
            (args.action not in {"E", "P"} and args.subject is None)):
        parser.error("Select the exact scenario or profile for E or P.")
    ledger = Ledger(protected_root())
    checkout(ledger)
    if args.action == "enroll":
        ledger.enroll()
        return
    state = ledger.inspect()
    if args.action == "inspect":
        print(json.dumps(state, indent=2))
        return
    if args.action != "M":
        ledger.admit(args.action, args.subject)
    from app.store import Store
    from app.chatgpt import ChatGPT
    provision = ledger.data["workspace"]
    workspace = safe_path(ledger.root / "workspaces" / provision["name"])
    require(all(safe_path(workspace / name).is_file() for name in ("encryption.dpapi", "app.sqlite3")),
            "Provision the dedicated encrypted lab workspace before executing.")
    require(sha256((workspace / "encryption.dpapi").read_bytes()).hexdigest() == provision["key_sha256"],
            "The lab workspace identity differs from approval.")
    for flag in ("AIMATE_FINAL_REVIEW_ENABLED", "AIMATE_FINAL_REVIEW_RESUME_ENABLED",
                 "AIMATE_FINAL_REVIEW_CALL_RESUME_ENABLED", "AIMATE_FINAL_COMPARISON_ENABLED"):
        os.environ[flag] = "1"
    store = Store(workspace)
    try:
        if args.action == "M":
            if not observe_monthly_budget(ledger, store):
                sys.exit(1)
            return
        lab = Lab(ledger, store, ChatGPT(store))
        if args.action == "E":
            asyncio.run(lab.evidence(args.subject))
        elif args.action in {"P", "G"}:
            asyncio.run(lab.access(args.subject or "G"))
        else:
            try:
                asyncio.run(lab.run_review("S" if args.action == "S" else "L", args.action == "L-pause"))
            except Pause:
                ledger.mark("L:paused")
                print("REV03_LAB_PAUSED_BEFORE_DISPATCH")
    finally:
        store.db.close()


if __name__ == "__main__":
    try:
        main()
    except Blocked as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
    except (Exception, KeyboardInterrupt):
        print("Controlled lab stopped. No raw error details were logged.", file=sys.stderr)
        sys.exit(1)
