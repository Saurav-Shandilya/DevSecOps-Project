import os

from alembic import context
from sqlalchemy import create_engine, pool

from devsecops.agents import models as ai_models  # noqa: F401
from devsecops.deployments import models as deployment_models  # noqa: F401
from devsecops.models import Base
from devsecops.pipelines import github_models  # noqa: F401
from devsecops.pipelines import models as pipeline_models  # noqa: F401
from devsecops.releases import models as release_models  # noqa: F401
from devsecops.remediation import models as remediation_models  # noqa: F401
from devsecops.repositories import models as repository_models  # noqa: F401
from devsecops.scanning import models as scan_models  # noqa: F401

url = os.environ["MIGRATION_DATABASE_URL"]

if context.is_offline_mode():
    context.configure(url=url, target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = create_engine(url, poolclass=pool.NullPool, hide_parameters=True)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()
