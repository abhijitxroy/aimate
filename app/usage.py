"""Local reported token ledger; prices are operator supplied, never invented invoices."""
import datetime as dt
from contextlib import contextmanager
import json
import math
import secrets
import time
import re

from app.usage_fields import cache_issue, counter


TOKEN_RATES = {"input_tokens": "input", "output_tokens": "output",
               "cache_read_input_tokens": "cache_read", "cache_creation_input_tokens": "cache_write"}


def estimate(tokens, rate, provider):
    if provider == "chatgpt" or not rate:
        return None
    if tokens.get("_incomplete") or not all(counter(tokens.get(key)) for key in ("input_tokens", "output_tokens")):
        return None
    # Older rows padded missing counters with zero. Their zero values cannot
    # establish coverage, except where cache reads prove reported input.
    if not tokens.get("_reported_fields") and not (
            (tokens["input_tokens"] or tokens.get("cache_read_input_tokens")) and tokens["output_tokens"]):
        return None
    return sum(tokens[key] * rate[field] for key, field in TOKEN_RATES.items() if counter(tokens.get(key))) / 1_000_000


def preferences(store):
    rows = store.rows("SELECT body FROM usage_preferences WHERE id=1")
    return json.loads(rows[0]["body"]) if rows else {"monthly_usd": 0, "mode": "warn"}


def save_budget(store, body):
    value = body.get("monthly_usd") if isinstance(body, dict) else None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 1000000:
        raise ValueError("Use a monthly USD budget from 0 to 1,000,000; zero disables it.")
    if body.get("mode") not in {"warn", "stop"}:
        raise ValueError("Choose warn or stop.")
    saved = {"monthly_usd": value, "mode": body["mode"]}
    store.execute("INSERT OR REPLACE INTO usage_preferences VALUES (1,?)", (json.dumps(saved),))
    return saved


def reconcile(store, body):
    if not isinstance(body, dict) or not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", str(body.get("month", ""))):
        raise ValueError("Use a billing month as YYYY-MM.")
    try:
        parsed=dt.datetime.strptime(body["month"],"%Y-%m")
        if not 1900<=parsed.year<=2100: raise ValueError()
    except ValueError:
        raise ValueError("Use a valid billing month.") from None
    model, amount = body.get("model"), body.get("amount")
    if not isinstance(model, str) or not 1 <= len(model.strip()) <= 200:
        raise ValueError("Provide the invoice's exact model ID.")
    if isinstance(amount, bool) or not isinstance(amount, (int, float)) or not math.isfinite(amount) or not 0 <= amount <= 1000000:
        raise ValueError("Provide a nonnegative billed USD amount.")
    key = body["month"] + ":" + model.strip()
    store.execute("INSERT OR REPLACE INTO usage_invoices VALUES (?,?,?,?)", (key, body["month"], model.strip(), amount))
    return {"saved": key}


@contextmanager
def snapshot(store):
    # SQLite starts a read snapshot on the first SELECT in this transaction.
    # Keep every accounting read on this connection until the report is built.
    with store.lock, store.db:
        store.db.execute("BEGIN")
        yield


def monthly(store, month=None):
    with snapshot(store):
        return _monthly_snapshot(store, month)


def _monthly_snapshot(store, month=None):
    month = month or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m")
    first = dt.datetime.strptime(month, "%Y-%m").replace(tzinfo=dt.timezone.utc)
    start = first.timestamp()
    end = (first + dt.timedelta(days=32)).replace(day=1).timestamp()
    rates = {r["model"]: r for r in store.rows("SELECT * FROM usage_rates")}
    values, unpriced, unpriced_models = {}, 0, set()
    for row in store.rows("SELECT * FROM usage_events WHERE created>=? AND created<?", (start, end)):
        model = row["model"]
        value = estimate(json.loads(row["tokens"]), rates.get(model), row["provider"])
        if value is None:
            unpriced += 1
            unpriced_models.add(model)
        else:
            values[model] = values.get(model, 0) + value
    missing_by_model = {row["model"]: row["count"] for row in store.rows(
        "SELECT model,count(*) AS count FROM usage_calls WHERE created>=? AND created<? AND status!='reported' GROUP BY model",
        (start, end))}
    missing = sum(missing_by_model.values())
    invoices = []
    for row in store.rows("SELECT * FROM usage_invoices WHERE month=?", (month,)):
        subtotal = values.get(row["model"])
        unpriced_model = row["model"] in unpriced_models
        missing_model = missing_by_model.get(row["model"], 0)
        invoices.append({**row, "estimated_usd": subtotal, "cost_coverage": coverage(subtotal, unpriced_model, missing_model),
                         "difference_usd": row["amount"] - subtotal if subtotal is not None and not (unpriced_model or missing_model) else None})
    budget = preferences(store)
    spent = sum(values.values())
    subtotal = spent if values or not (unpriced or missing) else None
    exceeded = bool(budget["monthly_usd"] and spent >= budget["monthly_usd"])
    status = ("disabled" if not budget["monthly_usd"] else "reached" if exceeded
              else "coverage_unknown" if unpriced or missing else "below_known_limit")
    return {"month": month, "estimated_usd": subtotal, "cost_coverage": coverage(subtotal, unpriced, missing),
            "unpriced_requests": unpriced, "missing_usage_calls": missing, "invoices": invoices,
            "budget": budget, "exceeded": exceeded, "budget_status": status}


class BudgetStopped(ValueError):
    """The known monthly spend reached the workspace stop limit."""


def enforce_budget(store, *, in_transaction=False):
    info = _monthly_snapshot(store) if in_transaction else monthly(store)
    if info["exceeded"] and info["budget"]["mode"] == "stop":
        raise BudgetStopped("AiMate monthly estimated budget reached. Review Usage & billing to change your budget.")


def coverage(subtotal, unpriced, missing):
    if subtotal is None:
        return "unavailable"
    return "partial" if unpriced or missing else "complete"


def normalize_tokens(provider, incoming):
    tokens = {key: incoming[key] for key in TOKEN_RATES if counter(incoming.get(key))}
    invalid = {key: "null" if incoming[key] is None else "invalid" for key in TOKEN_RATES
               if key in incoming and key not in tokens}
    details = incoming.get("input_tokens_details")
    cache = details.get("cached_tokens") if isinstance(details, dict) else None
    responses = provider in {"bedrock-openai", "chatgpt"}
    if responses and not any(key in incoming for key in ("input_tokens", "output_tokens", "input_tokens_details")):
        return {}
    if responses:
        # Responses reports aggregate input and a nested cache partition.
        # Discard conflicting flat fields (Messages counters) for this schema.
        for key in ("cache_read_input_tokens", "cache_creation_input_tokens"):
            tokens.pop(key, None)
        for key in ("input_tokens", "output_tokens"):
            if key not in incoming and incoming:
                invalid[key] = "missing"
    if responses or "input_tokens_details" in incoming:
        prompt = tokens.get("input_tokens")
        if prompt is not None and counter(cache) and cache <= prompt and "cache_read_input_tokens" not in tokens:
            tokens["cache_read_input_tokens"] = cache
            tokens["input_tokens"] -= cache
        elif (incoming and responses) or prompt != 0 or "input_tokens_details" in incoming or "cache_read_input_tokens" in tokens:
            invalid["cache_partition"] = cache_issue(incoming, "input_tokens_details")
            if prompt is None and counter(cache) and "cache_read_input_tokens" not in tokens:
                tokens["cache_read_input_tokens"] = cache
                invalid["cache_partition"] = "unverified"
            elif prompt is not None and "cache_read_input_tokens" in tokens:
                # The top-level count may overlap with inclusive input.
                tokens.pop("cache_read_input_tokens")
    for indicator, name in (("_cache_incomplete", "cache_partition"), ("_output_incomplete", "output_partition")):
        reason = incoming.get(indicator)
        if reason in ("missing", "null", "invalid", "unverified"):
            invalid.setdefault(name, reason)
    if invalid:
        tokens["_incomplete"] = invalid
    return tokens


def record(store, config, model, incoming, origin="Chat"):
    if not incoming:
        return False
    provider = config.get("ai", {}).get("provider", "anthropic")
    if provider == "ollama":
        store.execute("INSERT OR IGNORE INTO usage_rates VALUES (?,?,?,?,?)", (model, 0, 0, 0, 0))
    tokens = normalize_tokens(provider, incoming)
    if not tokens:
        return False
    tokens["_reported_fields"] = True
    store.execute("INSERT INTO usage_events VALUES (?,?,?,?,?,?)",
                  (secrets.token_hex(16), time.time(), provider, model, json.dumps(tokens), origin))
    return True


def bucket():
    return {**dict.fromkeys(TOKEN_RATES, 0), "requests": 0, "estimated_usd": 0,
            "unpriced_requests": 0, "missing_usage_calls": 0}


def report(store, days=30, offset=0):
    with snapshot(store):
        return _report_snapshot(store, days, offset)


def _report_snapshot(store, days, offset):
    if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= 366:
        raise ValueError("Choose 1–366 days.")
    if not -840 <= offset <= 840:
        raise ValueError("Invalid timezone offset.")
    timezone = dt.timezone(dt.timedelta(minutes=offset))
    today = dt.datetime.now(timezone).date()
    start = dt.datetime.combine(today - dt.timedelta(days=days - 1), dt.time.min, timezone).timestamp()
    rates = {r["model"]: r for r in store.rows("SELECT * FROM usage_rates")}
    daily, models = {}, {}
    total = bucket()
    for row in store.rows("SELECT * FROM usage_events WHERE created>=? ORDER BY created", (start,)):
        date = dt.datetime.fromtimestamp(row["created"], timezone).date().isoformat()
        model = row["model"]
        tokens = json.loads(row["tokens"])
        cost = estimate(tokens, rates.get(model), row["provider"])
        for target in (total, daily.setdefault(date, bucket()), models.setdefault(model, {"model": model, **bucket()})):
            for key in TOKEN_RATES:
                if counter(tokens.get(key)):
                    target[key] += tokens[key]
            target["requests"] += 1
            target["estimated_usd"] += cost if cost is not None else 0
            target["unpriced_requests"] += int(cost is None)
    for row in store.rows("SELECT created,model FROM usage_calls WHERE created>=? AND status!='reported'", (start,)):
        date = dt.datetime.fromtimestamp(row["created"], timezone).date().isoformat()
        model = row["model"]
        for target in (total, daily.setdefault(date, bucket()), models.setdefault(model, {"model": model, **bucket()})):
            target["missing_usage_calls"] += 1
    calls = store.rows("SELECT origin,status,count(*) AS count FROM usage_calls WHERE created>=? GROUP BY origin,status", (start,))
    for target in (total, *daily.values(), *models.values()):
        unknown = target["unpriced_requests"] or target["missing_usage_calls"]
        if target["requests"] == target["unpriced_requests"] and unknown:
            target["estimated_usd"] = None
        target["cost_coverage"] = coverage(target["estimated_usd"], target["unpriced_requests"], target["missing_usage_calls"])
    return {"days": days, "timezone_offset": offset, "totals": total,
            "daily": [{"date": key, **value} for key, value in sorted(daily.items())],
            "models": sorted(models.values(), key=lambda row: row["input_tokens"] + row["output_tokens"], reverse=True),
            "rates": list(rates.values()), "monthly": _monthly_snapshot(store),
            "bill_comparisons": [item for row in store.rows("SELECT DISTINCT month FROM usage_invoices ORDER BY month DESC LIMIT 24")
                                 for item in _monthly_snapshot(store,row["month"])["invoices"]],
            "calls": calls,
            "coverage": "Chat, routing and billable connection tests are tracked. Interrupted/failed calls without provider usage appear separately; their tokens and cost are unknown. Estimates use your current rates. Monthly budgets use UTC and check before each request; they cannot cap a request already in progress or unknown/unpriced spend. Invoice amounts are manually entered for comparison, not fetched from AWS. ChatGPT plan limits and organization spend remain with your provider."}


def save_rate(store, body):
    if not isinstance(body, dict) or not isinstance(body.get("model"), str) or not 1 <= len(body["model"].strip()) <= 200:
        raise ValueError("Provide a model ID.")
    values = []
    for field in ("input", "output", "cache_read", "cache_write"):
        value = body.get(field)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 100000:
            raise ValueError("Use nonnegative USD rates per million tokens.")
        values.append(value)
    store.execute("INSERT OR REPLACE INTO usage_rates VALUES (?,?,?,?,?)", (body["model"].strip(), *values))
    return {"saved": body["model"].strip()}
