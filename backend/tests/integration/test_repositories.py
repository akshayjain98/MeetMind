import uuid

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Project
from app.repositories.project import ProjectRepository
from tests.integration.test_models import make_profile

pytestmark = pytest.mark.integration


async def test_project_lookup_is_scoped_to_owner(session: AsyncSession) -> None:
    alice, bob = make_profile(), make_profile()
    project = Project(profile=alice, name="Alice's project")
    session.add_all([project, bob])
    await session.flush()

    repo = ProjectRepository(session)
    assert await repo.get_owned(project.id, alice.id) is project
    assert await repo.get_owned(project.id, bob.id) is None
    assert await repo.get_owned(uuid.uuid4(), alice.id) is None
    assert await repo.list_owned(bob.id) == []
    assert await repo.list_owned(alice.id) == [project]
