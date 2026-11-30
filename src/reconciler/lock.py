"""Reconcile lock: one Route53 TXT record, `is_reconciling.k53.<domain>`.

Replaces Step Functions as the guard against concurrent reconciles. The record
holds one of two values:

    "state=held ts=<epoch> id=<token>"   a reconcile is running  (is_reconciling = true)
    "state=idle ts=<epoch>"              last reconcile finished at ts (is_reconciling = false)

Route53 has no conditional write, but a change batch is atomic and a DELETE must
match the existing record exactly, while a CREATE fails if the record exists.
That makes compare-and-swap possible:

    acquire = CREATE held                      (no record yet)
            | DELETE <exact idle> + CREATE held   (idle for >= RECONCILE_INTERVAL_SECONDS)
            | DELETE <exact held> + CREATE held   (held for >= LOCK_STALE_SECONDS: crashed run)

If two invocations race, exactly one batch succeeds and the other gets
InvalidChangeBatch. The idle timestamp doubles as the rate limit, so a flood of
health-check pings starts at most one reconcile per interval.
"""
import os
import time
import uuid

from botocore.exceptions import ClientError

import store
from awsenv import log

LOCK_NAME = f"is_reconciling.{store.DATA_SUFFIX}."
MIN_INTERVAL = int(os.environ.get("RECONCILE_INTERVAL_SECONDS", "60"))
STALE_AFTER = int(os.environ.get("LOCK_STALE_SECONDS", "360"))


def _rrset(value: str) -> dict:
    return {
        "Name": LOCK_NAME,
        "Type": "TXT",
        "TTL": 5,
        "ResourceRecords": [{"Value": f'"{value}"'}],
    }


def _read():
    resp = store.r53.list_resource_record_sets(
        HostedZoneId=store.HOSTED_ZONE_ID,
        StartRecordName=LOCK_NAME,
        StartRecordType="TXT",
        MaxItems="1",
    )
    for rr in resp.get("ResourceRecordSets", []):
        if rr["Name"] == LOCK_NAME and rr["Type"] == "TXT":
            return rr
    return None


def _parse(rr: dict) -> dict:
    value = rr["ResourceRecords"][0]["Value"].strip().strip('"')
    return dict(part.split("=", 1) for part in value.split() if "=" in part)


def _apply(changes: list) -> bool:
    """Submit one atomic batch. False means we lost the race (or Route53 said no)."""
    try:
        store.r53.change_resource_record_sets(
            HostedZoneId=store.HOSTED_ZONE_ID, ChangeBatch={"Changes": changes}
        )
        return True
    except ClientError as e:
        if e.response["Error"]["Code"] in ("InvalidChangeBatch", "PriorRequestNotComplete"):
            return False
        raise


def acquire(now=None):
    """Return a token if we now hold the lock, else None."""
    now = int(time.time() if now is None else now)
    token = uuid.uuid4().hex[:12]
    held = _rrset(f"state=held ts={now} id={token}")
    rr = _read()
    if rr is None:
        return token if _apply([{"Action": "CREATE", "ResourceRecordSet": held}]) else None
    cur = _parse(rr)
    age = now - int(cur.get("ts", 0))
    if cur.get("state") == "held":
        if age < STALE_AFTER:
            log(f"lock held for {age}s by {cur.get('id')}; skipping")
            return None
        log(f"lock held for {age}s (stale after {STALE_AFTER}s); taking over")
    elif age < MIN_INTERVAL:
        log(f"last reconcile finished {age}s ago (< {MIN_INTERVAL}s); skipping")
        return None
    swapped = _apply([
        {"Action": "DELETE", "ResourceRecordSet": rr},
        {"Action": "CREATE", "ResourceRecordSet": held},
    ])
    return token if swapped else None


def release(token: str, now=None) -> None:
    """Flip held -> idle, but only if we still own the lock."""
    now = int(time.time() if now is None else now)
    rr = _read()
    if rr is None or _parse(rr).get("id") != token:
        log("lock no longer ours at release (taken over as stale); leaving it")
        return
    _apply([
        {"Action": "DELETE", "ResourceRecordSet": rr},
        {"Action": "CREATE", "ResourceRecordSet": _rrset(f"state=idle ts={now}")},
    ])
