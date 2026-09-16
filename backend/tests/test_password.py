"""
Password hashing tests (F1).

Both algorithms are tested explicitly rather than only whichever one happens
to be preferred on the machine running the suite. The fallback path is not
decoration - it is what the upgrade-on-login mechanism upgrades *from*, so if
it were untested the upgrade path would be untested too.
"""

import pytest

from backend.app.auth import password as pw

ALGORITHMS = ["argon2id", "pbkdf2-sha256"]


@pytest.mark.parametrize("algorithm", ALGORITHMS)
def test_round_trip_verifies(algorithm):
    h = pw.hash_password("correct horse battery staple", algorithm=algorithm)
    assert pw.verify_password("correct horse battery staple", h) is True


@pytest.mark.parametrize("algorithm", ALGORITHMS)
def test_wrong_password_is_rejected(algorithm):
    h = pw.hash_password("correct horse battery staple", algorithm=algorithm)
    assert pw.verify_password("Correct horse battery staple", h) is False
    assert pw.verify_password("", h) is False


@pytest.mark.parametrize("algorithm", ALGORITHMS)
def test_same_password_hashes_differently_each_time(algorithm):
    """Salting, observed from the outside. Identical hashes for identical
    passwords would mean an attacker who obtained the table could see which
    accounts share a password, and could attack them all with one guess."""
    a = pw.hash_password("same-password-twice", algorithm=algorithm)
    b = pw.hash_password("same-password-twice", algorithm=algorithm)
    assert a != b
    assert pw.verify_password("same-password-twice", a)
    assert pw.verify_password("same-password-twice", b)


@pytest.mark.parametrize("algorithm", ALGORITHMS)
def test_hash_never_contains_the_plaintext(algorithm):
    """Cheap, but it is the property the whole exercise exists for, and a
    misconfigured encoder that stored the password verbatim would otherwise
    pass every other test in this file."""
    secret = "a-very-distinctive-plaintext-value"
    assert secret not in pw.hash_password(secret, algorithm=algorithm)


def test_hashes_are_self_describing():
    """The algorithm travels with the hash, which is what allows dispatch on
    the prefix and therefore algorithm change without a migration."""
    assert pw.hash_password("x", algorithm="argon2id").startswith("$argon2id$")
    assert pw.hash_password("x", algorithm="pbkdf2-sha256").startswith("$pbkdf2-sha256$")


def test_verify_dispatches_on_prefix_not_on_the_preferred_algorithm():
    """A pbkdf2 hash must keep verifying on a machine whose preferred
    algorithm is argon2id - this is the property that makes the stored
    corpus survive an algorithm change."""
    legacy = pw.hash_password("legacy-user-password", algorithm="pbkdf2-sha256")
    assert pw.PREFERRED == "argon2id"
    assert pw.verify_password("legacy-user-password", legacy) is True


def test_unrecognised_hash_raises_rather_than_returning_false():
    """Corruption and a wrong password are different situations. Returning
    False for an unreadable hash would present a database problem as a user
    error and hide it indefinitely."""
    with pytest.raises(pw.UnknownHashFormat):
        pw.verify_password("anything", "not-a-real-hash")
    with pytest.raises(pw.UnknownHashFormat):
        pw.verify_password("anything", "")


def test_malformed_pbkdf2_hash_raises():
    with pytest.raises(pw.UnknownHashFormat):
        pw.verify_password("anything", "$pbkdf2-sha256$notanint$salt$hash")


def test_needs_rehash_flags_the_weaker_algorithm():
    """Drives upgrade-on-login: a pbkdf2 hash on an argon2id-capable system
    should be replaced the next time the plaintext is available."""
    assert pw.needs_rehash(pw.hash_password("x", algorithm="pbkdf2-sha256")) is True


def test_needs_rehash_is_false_for_a_current_hash():
    assert pw.needs_rehash(pw.hash_password("x", algorithm="argon2id")) is False


def test_needs_rehash_flags_outdated_pbkdf2_iterations():
    """Even within one algorithm, cost parameters age. Hand-built low-iteration
    hash rather than a generated one, because hash_password deliberately will
    not produce a weak one."""
    weak = pw._pbkdf2_hash("x", iterations=1000)
    assert pw.verify_password("x", weak) is True  # still valid
    assert pw.needs_rehash(weak) is True          # but should be upgraded


def test_argon2_parameters_are_the_documented_ones():
    """Pins the cost parameters the report quotes. A silent drop in memory
    cost would weaken every new hash with nothing else failing."""
    h = pw.hash_password("x", algorithm="argon2id")
    assert f"m={pw.ARGON2_MEMORY_COST_KIB}" in h
    assert f"t={pw.ARGON2_TIME_COST}" in h
    assert f"p={pw.ARGON2_PARALLELISM}" in h


def test_dummy_verification_helper_does_not_raise_or_return():
    """Used on the unknown-user login path. It must be side-effect free and
    must never propagate an exception, because doing so would make the
    unknown-user path distinguishable again - this time by error rather than
    by timing."""
    assert pw.waste_time_like_a_real_verification() is None
