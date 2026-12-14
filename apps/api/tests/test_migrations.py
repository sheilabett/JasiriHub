from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect


def test_migration_upgrades_and_downgrades(tmp_path) -> None:
    url = f"sqlite:///{tmp_path / 'm.db'}"
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", url)

    command.upgrade(cfg, "head")
    assert "enquiries" in inspect(create_engine(url)).get_table_names()

    command.downgrade(cfg, "base")
    assert "enquiries" not in inspect(create_engine(url)).get_table_names()
