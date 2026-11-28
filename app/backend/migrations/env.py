from logging.config import fileConfig


from alembic import context
from config import DATABASE_URL
from database.init_db import Base
import models.stocks  # noqa: F401

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _database_url() -> str:
    """Use the persisted application DATABASE_URL, falling back to the environment."""
    from database.configuration import initialize_configuration_database, load_all_settings

    try:
        initialize_configuration_database()
        persisted = load_all_settings().get("DATABASE_URL")
    except Exception as error:
        # Never fall back silently: that could migrate a different database
        # than the one the application uses.
        raise RuntimeError(
            "Unable to read the persisted DATABASE_URL from the settings database "
            f"({type(error).__name__}). Check CONFIG_DATABASE_URL and SETTINGS_ENCRYPTION_KEY."
        ) from None
    return persisted if isinstance(persisted, str) and persisted.strip() else DATABASE_URL


if config.attributes.get("connection") is None:
    config.set_main_option("sqlalchemy.url", _database_url().replace("%", "%%"))


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode.

    In this scenario we need to create an Engine
    and associate a connection with the context.

    """
    connection = config.attributes.get("connection")
    if connection is not None:
        # Called from init_database with the active application connection.
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
        return

    from database.configuration import _create_database_engine

    connectable = _create_database_engine(config.get_main_option("sqlalchemy.url"))
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
