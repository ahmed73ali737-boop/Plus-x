from tools.migrate_postgres import split_sql


def test_split_sql_ignores_semicolons_in_line_comments_and_strings():
    script="""-- migration header; this semicolon is not SQL
CREATE TABLE demo(id INTEGER, note TEXT);
-- another; comment
INSERT INTO demo(id,note) VALUES (1,'a;b');
"""
    statements=split_sql(script)
    assert len(statements)==2
    assert statements[0].startswith("CREATE TABLE demo")
    assert statements[1].startswith("INSERT INTO demo")
    assert "'a;b'" in statements[1]


def test_all_ops_sql_migrations_registered():
    from pathlib import Path
    from app.core.migrations import MIGRATION_PATHS

    ops_dir = Path(__file__).resolve().parents[1] / "ops"
    disk = sorted(p.name for p in ops_dir.glob("0[0-9][0-9]_*.sql") if not p.name.startswith("001_"))
    registered = [p.name for p in MIGRATION_PATHS]
    assert [f for f in disk if f not in registered] == []
    assert [f for f in registered if not (ops_dir / f).is_file()] == []

