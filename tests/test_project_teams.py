import os
os.environ['CLEARDB_DATABASE_URL'] = 'sqlite://'

import unittest
from types import SimpleNamespace as Record
from unittest.mock import Mock, patch
from fastapi import FastAPI
from modules.projects import manage
from routers.project import man


class ProjectTeamsTests(unittest.TestCase):
    def test_creation_attaches_unique_teams(self):
        db = Mock()
        with patch.object(manage, '_validate_project_teams', return_value=None), patch.object(manage, 'process_date_string'), patch.object(manage, 'create_project', return_value=Record(id=10)), patch.object(manage, 'create_wallet'), patch.object(manage, '_attach_project_teams') as attach:
            result = manage.insert_new_project(db, 1, 'Project', '2026-01-01', '2026-02-01', 3, team_ids=[2, 2, 4])
            self.assertTrue(result['status'])
            attach.assert_called_once_with(db=db, project_id=10, team_ids=[2, 4], user_id=3)

    def test_invalid_batch_does_not_create_project(self):
        with patch.object(manage, 'get_just_single_team_by_id', side_effect=[Record(status=1, deleted_at=None, created_by=3), None]), patch.object(manage, 'create_project') as create:
            result = manage.insert_new_project(Mock(), 1, 'Project', '', '', 3, team_ids=[2, 99])
            self.assertFalse(result['status'])
            create.assert_not_called()

    def test_attachment_restores_removed_link_and_skips_active_link(self):
        db = Mock()
        db.query.return_value.filter_by.return_value.first.side_effect = [None, Record(id=5, status=0, deleted_at='removed'), Record(id=6, status=1, deleted_at=None)]
        with patch.object(manage, 'create_project_team') as create, patch.object(manage, 'update_project_team') as update:
            manage._attach_project_teams(db, 10, [2, 3, 4], 7)
            create.assert_called_once_with(db=db, project_id=10, team_id=2, created_by=7)
            update.assert_called_once_with(db=db, project_team_id=5, values={'status': 1, 'deleted_at': None})

    def test_only_project_owner_can_change_teams(self):
        with patch.object(manage, 'get_just_single_project_by_id', return_value=Record(created_by=3)), patch.object(manage, '_attach_project_teams') as attach, patch.object(manage, 'delete_project_team') as delete:
            self.assertFalse(manage.add_teams_to_project(Mock(), 10, [2], 4)['status'])
            self.assertFalse(manage.remove_teams_from_project(Mock(), 10, [2], 4)['status'])
            attach.assert_not_called()
            delete.assert_not_called()

    def test_team_owner_validation(self):
        with patch.object(manage, 'get_just_single_team_by_id', return_value=Record(status=1, deleted_at=None, created_by=4)):
            self.assertFalse(manage._validate_project_teams(Mock(), [2], 3)['status'])

    def test_removal_only_deletes_association(self):
        db = Mock()
        db.query.return_value.filter.return_value.all.return_value = [Record(id=20)]
        with patch.object(manage, 'get_just_single_project_by_id', return_value=Record(created_by=3)), patch.object(manage, 'delete_project_team') as delete, patch.object(manage, 'delete_team') as delete_team:
            self.assertTrue(manage.remove_teams_from_project(db, 10, [2], 3)['status'])
            delete.assert_called_once_with(db=db, project_team_id=20)
            delete_team.assert_not_called()

    def test_endpoint_schemas(self):
        app = FastAPI()
        app.include_router(man.router)
        schema = app.openapi()
        for path in ['/projects/teams/add/{project_id}', '/projects/teams/remove/{project_id}']:
            self.assertIn('post', schema['paths'][path])
        self.assertIn('team_ids', schema['components']['schemas']['CreateProjectModel']['properties'])


if __name__ == '__main__':
    unittest.main()
