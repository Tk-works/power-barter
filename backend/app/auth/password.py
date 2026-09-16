"""
Password hashing (F1).

Algorithm: Argon2id, chosen with tk on 2026-09-16.

Why Argon2id rather than the alternatives:

  - It won the Password Hashing Competition (2015) and is OWASP's first
    recommendation for new applications. The property that matters is
    *memory-hardness*: Argon2id requires a configurable amount of RAM per
    hash, which removes most of the advantage an attacker gets from GPUs or
    ASICs. PBKDF2 and bcrypt are CPU-hard only, so a GPU farm attacks them far
    more cheaply per guess.
  - The "id" variant specifically is the hybrid: Argon2i's resistance to
    side-channel attacks on the first pass, Argon2d's resistance to
    time-memory trade-off attacks on the rest. RFC 9106 recommends it as the
    default choice when there is no reason to prefer one of the pure variants.
  - Plain SHA-256/SHA-512 (with or without a salt) are not password hashes at
    all - they are designed to be *fast*, which is precisely the wrong
    property here.

PBKDF2-HMAC-SHA256 is implemented alongside it, and is not decoration: it is
the fallback if argon2-cffi is ever unavailable, it is covered by its own
tests, and - most usefully - it gives the upgrade-on-login path below
something real to upgrade *from*, so that mechanism is proven rather than
hypothetical.

Hash format: PHC string format, e.g.

    $argon2id$v=19$m=65536,t=3,p=4$<salt>$<hash>
    $pbkdf2-sha256$600000$<salt>$<hash>

The algorithm travels *with* the hash. Two consequences worth stating, because
both are things this design buys and a bare hash column does not:

  1. Changing algorithm needs no migration. Old hashes keep verifying, because
     verify() dispatches on the prefix.
  2. needs_rehash() + the caller re-hashing on a successful login means stored
     hashes migrate themselves as users log in. This is the standard practice
     for rotating password hashing, and it is implemented here rather than
     left as a comment.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets

try:  # pragma: no cover - import-time branch, exercised by whichever env runs
    from argon2 import PasswordHasher
    from argon2 import exceptions as argon2_exceptions

    _ARGON2_AVAILABLE = True
except ImportError:  # pragma: no cover
    _ARGON2_AVAILABLE = False

# --- Parameters ------------------------------------------------------------
# Argon2id parameters follow the argon2-cffi defaults, which track the RFC
# 9106 / OWASP guidance (64 MiB memory, 3 iterations, 4 lanes). They are named
# here rather than left implicit so the report can quote them and so a future
# change is a visible diff.
ARGON2_TIME_COST = 3
ARGON2_MEMORY_COST_KIB = 65536  # 64 MiB
ARGON2_PARALLELISM = 4

# OWASP's current floor for PBKDF2-HMAC-SHA256. Deliberately high: the whole
# defence is making each guess expensive.
PBKDF2_ITERATIONS = 600_000
PBKDF2_SALT_BYTES = 16
PBKDF2_PREFIX = "$pbkdf2-sha256$"
ARGON2_PREFIX = "$argon2"

# Which algorithm new hashes use. Explicit rather than "whatever imported",
# because silently falling back to a weaker algorithm is exactly the kind of
# security regression that never gets noticed.
PREFERRED = "argon2id" if _ARGON2_AVAILABLE else "pbkdf2-sha256"


class UnknownHashFormat(ValueError):
    """Raised when a stored hash matches no known algorithm prefix."""


def _hasher() -> "PasswordHasher":
    return PasswordHasher(
        time_cost=ARGON2_TIME_COST,
        memory_cost=ARGON2_MEMORY_COST_KIB,
        parallelism=ARGON2_PARALLELISM,
    )


# --- PBKDF2 ----------------------------------------------------------------

def _pbkdf2_hash(password: str, *, salt: bytes | None = None,
                  iterations: int = PBKDF2_ITERATIONS) -> str:
    salt = os.urandom(PBKDF2_SALT_BYTES) if salt is None else salt
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return (f"{PBKDF2_PREFIX}{iterations}$"
            f"{base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}")


def _pbkdf2_verify(password: str, stored: str) -> bool:
    try:
        _, _algo, iterations, salt_b64, hash_b64 = stored.split("$")
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(hash_b64)
        iterations = int(iterations)
    except (ValueError, TypeError) as exc:
        raise UnknownHashFormat(f"malformed pbkdf2 hash: {exc}") from exc

    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    # compare_digest, not ==, so verification time does not depend on how many
    # leading bytes happen to match. A naive comparison leaks that through
    # timing, which is a practical attack against a remote endpoint.
    return hmac.compare_digest(candidate, expected)


# --- Public API ------------------------------------------------------------

def hash_password(password: str, *, algorithm: str | None = None) -> str:
    """
    Hash a password using the preferred algorithm (or an explicitly named one,
    which is what lets the tests exercise both paths on any machine).
    """
    algorithm = algorithm or PREFERRED
    if algorithm == "argon2id":
        if not _ARGON2_AVAILABLE:
            raise RuntimeError(
                "argon2id requested but argon2-cffi is not installed; "
                "run pip install -r requirements.txt"
            )
        return _hasher().hash(password)
    if algorithm == "pbkdf2-sha256":
        return _pbkdf2_hash(password)
    raise ValueError(f"unknown password hashing algorithm {algorithm!r}")


def verify_password(password: str, stored: str) -> bool:
    """
    Check a password against a stored hash, dispatching on the hash's own
    prefix. Returns False for a wrong password; raises UnknownHashFormat for a
    hash this code cannot interpret at all - those are different situations and
    collapsing them would hide corruption as a failed login.
    """
    if not stored:
        raise UnknownHashFormat("empty password hash")

    if stored.startswith(ARGON2_PREFIX):
        if not _ARGON2_AVAILABLE:  # pragma: no cover
            raise RuntimeError("stored hash is argon2 but argon2-cffi is not installed")
        try:
            return _hasher().verify(stored, password)
        except argon2_exceptions.VerifyMismatchError:
            return False
        except argon2_exceptions.InvalidHashError as exc:
            raise UnknownHashFormat(f"malformed argon2 hash: {exc}") from exc

    if stored.startswith(PBKDF2_PREFIX):
        return _pbkdf2_verify(password, stored)

    raise UnknownHashFormat(f"unrecognised password hash prefix: {stored[:16]!r}")


def needs_rehash(stored: str) -> bool:
    """
    True when a stored hash is not in the form hash_password() would produce
    today - a weaker algorithm, or Argon2id with outdated cost parameters.

    Callers re-hash on successful login (the only moment the plaintext is
    available), so stored hashes migrate themselves over time instead of
    requiring a flag day or leaving old users permanently on the old
    algorithm.
    """
    if stored.startswith(ARGON2_PREFIX):
        if PREFERRED != "argon2id":  # pragma: no cover
            return True
        return _hasher().check_needs_rehash(stored)
    if stored.startswith(PBKDF2_PREFIX):
        # Upgrade to argon2id where available; otherwise only if the iteration
        # count has fallen behind the current floor.
        if PREFERRED == "argon2id":
            return True
        try:
            iterations = int(stored.split("$")[2])
        except (IndexError, ValueError) as exc:  # pragma: no cover
            raise UnknownHashFormat(f"malformed pbkdf2 hash: {exc}") from exc
        return iterations < PBKDF2_ITERATIONS
    raise UnknownHashFormat(f"unrecognised password hash prefix: {stored[:16]!r}")


# A hash of a value nobody can supply, used to spend roughly the same time on
# a login for a non-existent user as for a real one. Without this, an attacker
# can enumerate valid usernames purely from response timing: the real path
# runs a deliberately slow KDF and the unknown-user path would otherwise
# return immediately.
_DUMMY_HASH = hash_password(secrets.token_urlsafe(32))


def waste_time_like_a_real_verification() -> None:
    """Constant-work path for unknown users. See _DUMMY_HASH."""
    try:
        verify_password("not-the-password", _DUMMY_HASH)
    except Exception:  # pragma: no cover - defensive; must never alter flow
        pass
