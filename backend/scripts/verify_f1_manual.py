"""
F1 manual verification, automated.

Companion to docs/report/evidence/f1_manual_verification_flow.mermaid /
.drawio and docs/FRONTEND_ROADMAP.md stage F1. That diagram describes a
by-hand tour against a *running* server; this script performs the exact same
five phases (A baseline, B auth happy path, C adversarial probes, D CSRF and
server-side revocation, E password module) and prints a PASS/FAIL/GAP line
per decision node, in the same order the diagram draws them.

Why a standalone HTTP script rather than another pytest file: the 148 tests
in backend/tests/ already prove each of these properties in isolation, fast,
against FastAPI's in-process TestClient. This script proves the same
properties as one continuous story, over a real TCP socket, against whatever
is actually listening on --base-url - which is what actually catches a
deployment-config mistake (e.g. cookies_secure set wrong for the environment)
that an in-process TestClient cannot see, because TestClient never leaves the
process. Both are kept: the pytest suite is the fast, CI-friendly proof; this
script is the "does the real deployed thing behave the way the report claims"
proof, and its console output is meant to be pasted next to the diagram.

Usage:
    python -m backend.scripts.verify_f1_manual --username memberA

Password is never accepted as a --password argument, for the same reason
backend/scripts/create_user.py refuses one: a CLI argument lands in shell
history and the process table. Set POWERBARTER_TEST_PASSWORD in the
environment, or leave it unset and the script will prompt.

Phase C deliberately fails login enough times to trigger the real lockout,
which then holds for LOGIN_WINDOW (15 minutes, see
backend/app/models/accounts.py). Point this at a disposable test account, not
one you need again in the next 15 minutes. Pass --skip-lockout to run every
other phase without doing that.

Re-running this script against the SAME account within that 15-minute window
carries the lockout over from the previous run: the enumeration-resistance
check needs a clean failure count to mean anything, so Phase C detects an
already-locked account and reports that check as SKIP (with the reason)
rather than a misleading FAIL - and still confirms the lockout continues to
hold. Use a different account, or wait out the window, to see the full
clean-start sequence.

Exit code is 0 if every check passed (GAP is an expected pass, not a
failure), non-zero otherwise - so this can be dropped into a CI step or
scripted re-run as easily as it can be run by hand for the report.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
import time
import uuid

import httpx

from backend.app.auth import password as pw
from backend.app.models import db
from backend.app.models.accounts import LOGIN_MAX_FAILURES, LOGIN_WINDOW

DEFAULT_BASE_URL = "http://127.0.0.1:8000"
SESSION_COOKIE = "pb_session"
CSRF_COOKIE = "pb_csrf"
CSRF_HEADER = "X-CSRF-Token"

results: list[tuple[str, str, str, str]] = []  # (phase, step, status, detail)


def record(phase: str, step: str, status: str, detail: str = "") -> bool:
    results.append((phase, step, status, detail))
    tail = f" ({detail})" if detail else ""
    print(f"  [{status}] {step}{tail}")
    return status in ("PASS", "GAP")


def check(phase: str, step: str, condition: bool, detail: str = "") -> bool:
    return record(phase, step, "PASS" if condition else "FAIL", detail)


def gap(phase: str, step: str, condition: bool, detail: str = "") -> bool:
    """Same as check(), but the *passing* branch is an expected, documented
    gap rather than a clean pass - see the GAP node in the diagram (F1 has no
    per-user scoping yet; closing it is F2's entire job)."""
    return record(phase, step, "GAP" if condition else "FAIL", detail)


def skip(phase: str, step: str, reason: str) -> None:
    record(phase, step, "SKIP", reason)


# --------------------------------------------------------------------------
# Phase A - baseline, no authentication
# --------------------------------------------------------------------------

def phase_a(client: httpx.Client, health_wait: float) -> None:
    print("\n=== Phase A: baseline, no authentication ===")

    r1 = client.get("/health")
    body1 = r1.json() if r1.status_code == 200 else {}
    check("A", "GET /health returns 200", r1.status_code == 200,
          f"status={r1.status_code}")
    # Compared against db.SCHEMA_VERSION rather than a hardcoded number -
    # this line broke once already (F2.4 bumped 3 -> 4) precisely because it
    # was hardcoded, and the fix is to stop that being possible again rather
    # than to fix the number a second time.
    check("A", f"schema_version == db.SCHEMA_VERSION ({db.SCHEMA_VERSION})",
          body1.get("schema_version") == db.SCHEMA_VERSION,
          f"schema_version={body1.get('schema_version')}")

    time.sleep(health_wait)
    r2 = client.get("/health")
    body2 = r2.json() if r2.status_code == 200 else {}
    received1 = sum(n.get("received", 0) for n in body1.get("decoder_stats", {}).values())
    received2 = sum(n.get("received", 0) for n in body2.get("decoder_stats", {}).values())
    check("A", "decoder_stats climbing across two calls", received2 > received1,
          f"received {received1} -> {received2} over {health_wait}s "
          f"(replay_active={body2.get('replay_active')})")

    r3 = client.get("/telemetry/latest")
    rows = r3.json() if r3.status_code == 200 else []
    all_synthetic = r3.status_code == 200 and bool(rows) and \
        all(row.get("source") == "synthetic" for row in rows)
    check("A", "every /telemetry/latest row is source=synthetic", all_synthetic,
          f"status={r3.status_code} rows={len(rows)}")


# --------------------------------------------------------------------------
# Phase B - authentication happy path
# --------------------------------------------------------------------------

def phase_b(client: httpx.Client, username: str, password: str) -> str | None:
    """Returns the raw session token captured right after login, so Phase D
    can prove server-side revocation later even if the client's own cookie
    jar drops the cookie on logout. None if login did not succeed."""
    print("\n=== Phase B: authentication happy path ===")

    r1 = client.post("/auth/login", json={"username": username, "password": password})

    if r1.status_code == 429:
        # Locked out is the CORRECT response here, not a Phase B defect - it
        # means this account is still inside a previous run's LOGIN_WINDOW
        # (see the identical note on Phase C, which is where this state most
        # likely came from). Reporting it as FAIL would say "the happy path
        # is broken," which is the opposite of what a 429 on a known-locked
        # account demonstrates. A 401 or 500 here would still be a real FAIL.
        skip("B", "POST /auth/login -> 200 with both cookies set",
             f"{username} is currently locked out (429), most likely carried "
             f"over from an earlier lockout probe; use a fresh account or "
             f"wait out LOGIN_WINDOW to exercise Phase B")
        return None

    has_session = SESSION_COOKIE in client.cookies
    has_csrf = CSRF_COOKIE in client.cookies
    ok = check("B", "POST /auth/login -> 200 with both cookies set",
               r1.status_code == 200 and has_session and has_csrf,
               f"status={r1.status_code} pb_session={'set' if has_session else 'missing'} "
               f"pb_csrf={'set' if has_csrf else 'missing'}")
    if not ok:
        return None
    captured_token = client.cookies.get(SESSION_COOKIE)

    r2 = client.get("/auth/me")
    profile = r2.json() if r2.status_code == 200 else {}
    check("B", "GET /auth/me returns household_name and node_ids",
          r2.status_code == 200 and profile.get("household_name") and profile.get("node_ids"),
          f"status={r2.status_code} household_name={profile.get('household_name')!r} "
          f"node_ids={profile.get('node_ids')}")

    return captured_token


# --------------------------------------------------------------------------
# Phase C - adversarial probes
# --------------------------------------------------------------------------

def phase_c(client: httpx.Client, base_url: str, username: str, password: str,
            skip_lockout: bool) -> None:
    print("\n=== Phase C: adversarial probes ===")

    fake_username = f"__nonexistent_{uuid.uuid4().hex[:8]}"
    r_unknown = client.post("/auth/login", json={"username": fake_username, "password": "x"})
    r_wrongpw = client.post("/auth/login", json={"username": username, "password": "definitely-wrong"})

    # is_locked_out() in accounts.py counts failures cumulatively by username
    # string, across every call site - so if this account is still inside a
    # previous run's LOGIN_WINDOW, r_wrongpw above comes back 429, not 401,
    # and the enumeration-resistance comparison below is not testing what it
    # claims to (it needs a clean, unthrottled account on both sides). Detect
    # that case explicitly rather than report a misleading FAIL.
    already_locked = r_wrongpw.status_code == 429
    if already_locked:
        skip("C", "unknown-user vs wrong-password -> byte-identical 401",
             f"{username} is still inside a previous run's {int(LOGIN_WINDOW.total_seconds() // 60)}-"
             f"minute lockout window (status={r_wrongpw.status_code}); use a fresh "
             f"account or wait it out to exercise this check")
    else:
        identical = (r_unknown.status_code == r_wrongpw.status_code == 401
                     and r_unknown.text == r_wrongpw.text)
        check("C", "unknown-user vs wrong-password -> byte-identical 401",
              identical,
              f"unknown={r_unknown.status_code}/{r_unknown.text!r} "
              f"wrong_pw={r_wrongpw.status_code}/{r_wrongpw.text!r}")

    if skip_lockout:
        skip("C", "repeated failures eventually lock out, and the lockout holds", "--skip-lockout")
    elif already_locked:
        r_correct = client.post("/auth/login", json={"username": username, "password": password})
        check("C", "lockout carried over from a previous run still holds "
                   "(and is not lifted by the correct password)",
              r_correct.status_code == 429, f"status={r_correct.status_code}")
    else:
        # r_wrongpw above already used up one of this username's failures
        # (recent_failure_count is cumulative across every code path that
        # calls record_login_attempt, not just this loop) - so the loop is
        # NOT assumed to start from a clean slate. Instead of hardcoding a
        # fixed "fail N times, expect 429 on attempt N+1", it fails
        # repeatedly, up to a safety cap, and records exactly where the
        # 401 -> 429 transition happens. The property under test is "the
        # throttle counts every prior attempt against this username,
        # including the enumeration probe above, and once it trips it stays
        # tripped" - not a specific attempt number, which depends on state
        # this script itself just created.
        safety_cap = LOGIN_MAX_FAILURES + 3
        statuses = []
        for _ in range(safety_cap):
            r = client.post("/auth/login", json={"username": username, "password": "definitely-wrong"})
            statuses.append(r.status_code)
            if r.status_code == 429:
                break
        tripped = bool(statuses) and statuses[-1] == 429
        clean_until_tripped = tripped and all(s == 401 for s in statuses[:-1])
        check("C", f"repeated failures against the same username eventually "
                   f"return 429 (LOGIN_MAX_FAILURES={LOGIN_MAX_FAILURES}), with "
                   f"only 401s before that",
              tripped and clean_until_tripped,
              f"statuses={statuses} (stopped at first 429, or after "
              f"{safety_cap} attempts)")

        if tripped:
            r_wrong_again = client.post("/auth/login", json={"username": username, "password": "definitely-wrong"})
            r_correct = client.post("/auth/login", json={"username": username, "password": password})
            check("C", "lockout holds for further wrong attempts and for the correct password",
                  r_wrong_again.status_code == 429 and r_correct.status_code == 429,
                  f"wrong={r_wrong_again.status_code} correct={r_correct.status_code}")
        else:
            skip("C", "lockout holds for further wrong attempts and for the correct password",
                 f"never observed a 429 within {safety_cap} attempts")

    # Fresh, cookie-less client: this must NOT reuse `client`'s jar, or the
    # request would carry the session cookie from Phase B and prove nothing
    # about the unauthenticated case.
    with httpx.Client(base_url=base_url, timeout=10.0) as anon:
        r_latest = anon.get("/telemetry/latest")
    rows = r_latest.json() if r_latest.status_code == 200 else []
    node_ids = {row.get("node_id") for row in rows}
    returns_everything = r_latest.status_code == 200 and bool(rows)
    gap("C", "GET /telemetry/latest with no cookie still returns all nodes' "
             "data (expected gap - F1 has no scoping; F2 closes this)",
        returns_everything,
        f"status={r_latest.status_code} rows={len(rows)} distinct_node_ids={sorted(node_ids)}")


# --------------------------------------------------------------------------
# Phase D - CSRF and server-side revocation
# --------------------------------------------------------------------------

def phase_d(client: httpx.Client, base_url: str, captured_token: str | None) -> None:
    print("\n=== Phase D: CSRF and server-side revocation ===")

    if captured_token is None:
        skip("D", "logout without CSRF header -> 403", "Phase B did not produce a session")
        skip("D", "logout with CSRF header -> 200", "Phase B did not produce a session")
        skip("D", "old token rejected after logout (server-side revocation)",
             "Phase B did not produce a session")
        return

    r1 = client.post("/auth/logout")  # no X-CSRF-Token header
    check("D", "POST /auth/logout without X-CSRF-Token -> 403", r1.status_code == 403,
          f"status={r1.status_code}")

    csrf_value = client.cookies.get(CSRF_COOKIE)
    r2 = client.post("/auth/logout", headers={CSRF_HEADER: csrf_value or ""})
    check("D", "POST /auth/logout with X-CSRF-Token -> 200", r2.status_code == 200,
          f"status={r2.status_code}")

    # The point of this check is server-side revocation specifically, not
    # "did the client delete its own cookie" - a Set-Cookie deletion header
    # only proves the *client* was told to forget the token, not that the
    # *server* would still reject it if an attacker had captured it earlier.
    # So this deliberately bypasses whatever `client`'s own jar did with the
    # Set-Cookie deletion and replays the exact pre-logout token by hand.
    with httpx.Client(base_url=base_url, timeout=10.0,
                       cookies={SESSION_COOKIE: captured_token}) as replay:
        r3 = replay.get("/auth/me")
    check("D", "the exact pre-logout session token is rejected after logout",
          r3.status_code == 401, f"status={r3.status_code}")


# --------------------------------------------------------------------------
# Phase E - password module, no network
# --------------------------------------------------------------------------

def phase_e() -> None:
    print("\n=== Phase E: password module (no server needed) ===")

    sample = "CorrectHorseBatteryStaple!"
    h1 = pw.hash_password(sample)
    h2 = pw.hash_password(sample)
    check("E", "hashing the same password twice gives different hashes (salt)",
          h1 != h2, f"h1[:24]={h1[:24]!r} h2[:24]={h2[:24]!r}")

    check("E", "verify_password() accepts the correct password",
          pw.verify_password(sample, h1))
    check("E", "verify_password() rejects a wrong password",
          not pw.verify_password("wrong password entirely", h1))

    # Expectation follows the module's own PREFERRED flag rather than a
    # hardcoded assumption, so this does not spuriously fail on a machine
    # where argon2-cffi is not installed and PBKDF2 is legitimately current.
    pbkdf2_hash = pw.hash_password(sample, algorithm="pbkdf2-sha256")
    expect_upgrade = pw.PREFERRED == "argon2id"
    check("E", f"needs_rehash() on a pbkdf2 hash == (PREFERRED == 'argon2id') [PREFERRED={pw.PREFERRED!r}]",
          pw.needs_rehash(pbkdf2_hash) == expect_upgrade,
          f"needs_rehash={pw.needs_rehash(pbkdf2_hash)} expected={expect_upgrade}")


# --------------------------------------------------------------------------

def summarise() -> int:
    print("\n=== Summary ===")
    counts = {"PASS": 0, "GAP": 0, "FAIL": 0, "SKIP": 0}
    for _, _, status, _ in results:
        counts[status] = counts.get(status, 0) + 1
    for status in ("PASS", "GAP", "SKIP", "FAIL"):
        print(f"  {status}: {counts[status]}")

    failures = [r for r in results if r[2] == "FAIL"]
    if failures:
        print("\nFailed checks:")
        for phase, step, _, detail in failures:
            print(f"  Phase {phase}: {step}" + (f" ({detail})" if detail else ""))
        return 1

    print("\nAll checks passed (GAP entries are expected at F1 - see the note "
          "on each). F1 verified by hand, automated.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Automated version of the F1 manual verification tour "
                     "(docs/report/evidence/f1_manual_verification_flow.mermaid)")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL,
                         help=f"running backend to test against (default: {DEFAULT_BASE_URL})")
    parser.add_argument("--username", required=True,
                         help="an existing account, e.g. one created with "
                              "backend.scripts.create_user")
    parser.add_argument("--phases", default="ABCDE",
                         help="subset of ABCDE to run, in order (default: ABCDE). "
                              "C and D depend on the session B establishes.")
    parser.add_argument("--skip-lockout", action="store_true",
                         help="skip the part of Phase C that deliberately locks "
                              "the account out for 15 minutes")
    parser.add_argument("--health-wait", type=float, default=3.0,
                         help="seconds between the two /health calls in Phase A "
                              "(default: 3.0)")
    args = parser.parse_args(argv)

    password = os.environ.get("POWERBARTER_TEST_PASSWORD")
    if password is None and any(p in args.phases for p in "BCD"):
        password = getpass.getpass(f"Password for {args.username}: ")

    print(f"Target: {args.base_url}  Phases: {args.phases}")

    with httpx.Client(base_url=args.base_url, timeout=10.0) as client:
        captured_token = None
        if "A" in args.phases:
            phase_a(client, args.health_wait)
        if "B" in args.phases:
            captured_token = phase_b(client, args.username, password)
        if "C" in args.phases:
            phase_c(client, args.base_url, args.username, password, args.skip_lockout)
        if "D" in args.phases:
            phase_d(client, args.base_url, captured_token)

    if "E" in args.phases:
        phase_e()

    return summarise()


if __name__ == "__main__":
    sys.exit(main())
