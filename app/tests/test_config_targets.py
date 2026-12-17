from pathlib import Path

import pytest

from ibstatus.config import database_url_from_env, load_settings
from ibstatus.targets import TargetConfigError, load_targets, parse_targets

REPO_TARGETS = Path(__file__).resolve().parents[2] / "config" / "targets.yaml"


def test_database_url_prefers_explicit_url() -> None:
    assert database_url_from_env({"DATABASE_URL": "postgresql://x"}) == "postgresql://x"


def test_database_url_built_from_parts_escapes_password() -> None:
    url = database_url_from_env(
        {
            "DB_HOST": "db",
            "DB_PORT": "6543",
            "DB_NAME": "n",
            "DB_USER": "u",
            "DB_PASSWORD": "p@ss/w",
        }
    )
    assert url == "postgresql+psycopg://u:p%40ss%2Fw@db:6543/n"


def test_database_password_from_file(tmp_path: Path) -> None:
    pw = tmp_path / "password"
    pw.write_text("s3cret\n")
    url = database_url_from_env({"DB_PASSWORD_FILE": str(pw), "DB_PASSWORD": "ignored"})
    assert url == "postgresql+psycopg://ibstatus:s3cret@localhost:5432/ibstatus"


def test_load_settings_defaults() -> None:
    s = load_settings({})
    assert s.check_interval == 60
    assert s.check_timeout == 10
    assert s.targets_file == "/config/targets.yaml"


def test_repo_targets_file_is_valid() -> None:
    targets = load_targets(REPO_TARGETS)
    ids = [t.id for t in targets]
    assert len(ids) == 6
    tokan = next(t for t in targets if t.id == "tokan-israel")
    assert tokan.url == "https://" + "תוקן.ישראל".encode("idna").decode()


@pytest.mark.parametrize(
    ("data", "msg"),
    [
        (None, "'targets' list"),
        ({"targets": ["x"]}, "mapping"),
        ({"targets": [{"id": "Bad_ID", "url": "https://a"}]}, "invalid target id"),
        ({"targets": [{"id": "a", "url": "ftp://a"}]}, "invalid url"),
        (
            {"targets": [{"id": "a", "url": "https://a"}, {"id": "a", "url": "https://b"}]},
            "duplicate",
        ),
    ],
)
def test_parse_targets_rejects_bad_config(data: object, msg: str) -> None:
    with pytest.raises(TargetConfigError, match=msg):
        parse_targets(data)


def test_name_defaults_to_id() -> None:
    [t] = parse_targets({"targets": [{"id": "a", "url": "https://a"}]})
    assert t.name == "a"
