import os
os.environ['CLEARDB_DATABASE_URL'] = 'sqlite://'

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from fastapi import FastAPI
from sqlalchemy.orm import configure_mappers
from modules.projects import manage
from routers.project import man, tea
from schemas.proj import RoleModel, TeamModel


class TeamRolesTests(unittest.TestCase):
    def test_routes_and_schema_ownership(self):
        configure_mappers()
        app = FastAPI()
        app.include_router(man.router)
        app.include_router(tea.router)
        schema = app.openapi()
        self.assertIn('/teams/roles/create', schema['paths'])
        self.assertIn('/teams/invites/send', schema['paths'])
        self.assertFalse(any(p.startswith(('/projects/roles', '/projects/invites')) for p in schema['paths']))
        models = schema['components']['schemas']
        self.assertIn('team_id', models['CreateRoleModel']['required'])
        self.assertNotIn('roles', models['CreateProjectModel']['properties'])
        self.assertIn('roles', models['CreateTeamModel']['properties'])
        self.assertIn('teams', models['ProjectModel']['properties'])
        role = RoleModel.model_validate(SimpleNamespace(id=1, team_id=2))
        team = TeamModel.model_validate(SimpleNamespace(id=2, name='Team', status=1, created_by=3, roles=[role]))
        self.assertEqual(team.roles[0].team_id, 2)

    def test_role_creation_uses_team_owner(self):
        team = SimpleNamespace(id=2, created_by=3, deleted_at=None)
        with patch.object(manage, 'get_just_single_team_by_id', return_value=team), patch.object(manage, 'create_role') as create:
            self.assertFalse(manage.insert_new_role(Mock(), 4, 2, 'Engineer')['status'])
            create.assert_not_called()
            self.assertTrue(manage.insert_new_role(Mock(), 3, 2, 'Engineer')['status'])
            self.assertEqual(create.call_args.kwargs['team_id'], 2)
            self.assertTrue(manage.insert_multiple_new_role(Mock(), 3, 2, [{'name': 'Designer', 'fee': 10}])['status'])

    def test_invitation_rejects_role_from_another_team(self):
        with patch.object(manage, 'get_just_single_role_by_id', return_value=SimpleNamespace(team_id=2, deleted_at=None)), patch.object(manage, 'create_invite') as create:
            self.assertFalse(manage.send_invite(Mock(), user_id=3, team_id=4, role_id=1)['status'])
            create.assert_not_called()

    def test_membership_resolves_all_projects_and_empty_membership(self):
        with patch.object(manage, 'get_role_ids_from_roles_users_by_user_id', return_value=[1]), patch.object(manage, 'get_teams_ids_from_roles_using_role_ids', return_value=[2]), patch.object(manage, 'get_project_ids_from_teams_using_team_ids', return_value=[10, 11]), patch.object(manage, 'get_projects') as projects, patch.object(manage, 'paginate'):
            manage.retrieve_projects(Mock(), user_id=3, active=1)
            self.assertEqual(projects.call_args.kwargs['filters']['ids'], [10, 11])
        with patch.object(manage, 'get_role_ids_from_roles_users_by_user_id', return_value=[]), patch.object(manage, 'get_projects') as projects, patch.object(manage, 'paginate'):
            manage.retrieve_projects(Mock(), user_id=3, active=1)
            self.assertEqual(projects.call_args.kwargs['filters']['ids'], [])


if __name__ == '__main__':
    unittest.main()
