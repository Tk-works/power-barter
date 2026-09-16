"""
Configuration tests (F0).

Two things are being protected here. First, that settings are validated rather
than coerced silently or blowing up deep inside startup. Second - and this is
the one that matters for the project's results - that replay semantics are
byte-for-byte what they were before Settings existed, because every test
fixture and every documented run command depends on POWERBARTER_REPLAY="0"
meaning off and anything else meaning on. A subtly "improved" truthiness check
(accepting "false", "no", "off") would silently turn replay ON for anyone whose
habit was POWERBARTER_REPLAY=false, mixing synthetic rows into a real logging
session.
"""

import pytest
from pydantic import ValidationError

from backend.app.config import DEFAULT_DB_PATH, ENV_DB, ENV_REPLAY, \
    ENV_REPLAY_INTERVAL_S, Settings


def test_defaults_match_the_previous_inline_values():
    """The pre-F0 behaviour: replay on, 5 second interval, database under
    backend/. Changing any of these silently changes how the system behaves
    for anyone who has not set the variables."""
    s = Settings()
    assert s.db_path == DEFAULT_DB_PATH
    assert s.replay_enabled is True
    assert s.replay_interval_s == 5.0


def test_from_env_reads_an_explicit_mapping():
    """from_env accepts a mapping so configuration is testable without
    monkeypatching os.environ - the same reason db.get_connection accepts
    ':memory:'."""
    s = Settings.from_env({
        ENV_DB: "/tmp/x.db",
        ENV_REPLAY: "0",
        ENV_REPLAY_INTERVAL_S: "2.5",
    })
    assert s.db_path == "/tmp/x.db"
    assert s.replay_enabled is False
    assert s.replay_interval_s == 2.5


def test_replay_is_disabled_only_by_the_exact_string_zero():
    """
    Frozen semantics, asserted case by case. "0" disables; every other value -
    including ones a reader might *expect* to disable it - leaves replay on,
    exactly as the original os.environ.get(...) != "0" comparison did.
    """
    assert Settings.from_env({ENV_REPLAY: "0"}).replay_enabled is False
    assert Settings.from_env({ENV_REPLAY: "1"}).replay_enabled is True
    assert Settings.from_env({}).replay_enabled is True
    # Deliberately documented as NOT disabling replay - this is the trap the
    # frozen comparison creates, and the test records it rather than hiding it.
    assert Settings.from_env({ENV_REPLAY: "false"}).replay_enabled is True
    assert Settings.from_env({ENV_REPLAY: "off"}).replay_enabled is True


def test_non_positive_replay_interval_is_rejected():
    """A zero or negative interval would spin the replay loop without
    yielding. Caught at construction with a named field rather than as a
    mysterious busy loop at runtime."""
    with pytest.raises(ValidationError):
        Settings(replay_interval_s=0)
    with pytest.raises(ValidationError):
        Settings(replay_interval_s=-1)


def test_unparseable_interval_raises_rather_than_defaulting():
    """Silently falling back to the default on a typo would be worse than
    failing: the run would look configured when it was not."""
    with pytest.raises(ValueError):
        Settings.from_env({ENV_REPLAY_INTERVAL_S: "abc"})


def test_describe_states_whether_data_will_be_synthetic():
    """describe() goes in the startup log specifically so the replay-on case
    is visible before a logging session, not discovered afterwards in the
    data."""
    on = Settings(replay_enabled=True).describe()
    off = Settings(replay_enabled=False).describe()
    assert "synthetic" in on
    assert "real data only" in off
