"""The synthetic exercise must never use an existing database or a remote server."""
from types import SimpleNamespace
import pytest
from tools import rehearse_http_readiness as rehearsal


@pytest.mark.parametrize("environment,host,database,query,existing", [
    ("production", "postgres", "eventna_http_test", {}, []),
    ("test", "db.remote", "eventna_http_test", {}, []),
    ("test", "postgres", "eventna", {}, []),
    ("test", "postgres", "eventna_http_test", {"host": "remote"}, []),
    ("test", "postgres", "eventna_http_test", {}, ["px_sites"]),
])
def test_refuse_nonempty_or_wrong_database(monkeypatch, environment, host, database, query, existing):
    import sqlalchemy
    monkeypatch.setenv("PULSEX_ENV", environment)
    url = SimpleNamespace(host=host, database=database, query=query)
    monkeypatch.setattr(sqlalchemy, "inspect", lambda _: SimpleNamespace(get_table_names=lambda: existing))
    with pytest.raises(RuntimeError, match="EMPTY_TEST_DATABASE_REQUIRED"):
        rehearsal.prepare(SimpleNamespace(url=url))


def test_docker_uses_only_local_socket_and_drops_inherited_context(monkeypatch):
    def inspect(command, **kwargs):
        assert command[:2] == ["docker", "--host=unix:///var/run/docker.sock"]
        assert all(not name.startswith("DOCKER_") for name in kwargs["env"])
        assert kwargs["timeout"] == 180
        return "ok"
    monkeypatch.setenv("DOCKER_HOST", "tcp://example.invalid")
    monkeypatch.setenv("DOCKER_CONTEXT", "remote")
    monkeypatch.setattr(rehearsal.subprocess, "run", inspect)
    assert rehearsal.docker("info") == "ok"
