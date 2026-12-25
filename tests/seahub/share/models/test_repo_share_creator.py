from unittest.mock import patch
from uuid import uuid4

from django.test import TestCase
from seaserv import seafile_api

from seahub.handlers import repo_deleted_cb
from seahub.organizations.signals import org_deleted
from seahub.share.models import RepoShareCreator
from seahub.signals import repo_deleted
from seahub.utils import transfer_repo


class RepoShareCreatorTest(TestCase):

    def setUp(self):
        self.repo_id = str(uuid4())
        self.shared_repo_id = str(uuid4())
        self.creators = RepoShareCreator.objects

    def test_set_update_and_delete_user_creator_case_insensitively(self):
        creator, created = self.creators.set_creator(
            self.repo_id, self.repo_id, 'user', 'Recipient@Example.com', 'Creator@Example.com')
        self.assertTrue(created)
        self.assertEqual(creator.share_to, 'recipient@example.com')
        self.assertEqual(creator.creator, 'creator@example.com')
        self.assertEqual(creator.org_id, -1)

        updated, created = self.creators.set_creator(
            self.repo_id, self.repo_id, 'user', 'RECIPIENT@example.com', 'Other@Example.com', org_id=12)
        self.assertFalse(created)
        self.assertEqual(updated.pk, creator.pk)
        self.assertEqual(updated.created_at, creator.created_at)
        self.assertEqual(updated.org_id, 12)
        self.assertEqual(self.creators.get_creator_map([self.repo_id], share_type='user'), {
            (self.repo_id, 'user', 'recipient@example.com'): 'other@example.com',
        })
        self.creators.delete_creator(self.repo_id, 'user', 'RECIPIENT@EXAMPLE.COM')
        self.assertFalse(self.creators.exists())

    def test_get_creator_map_filters_by_repo_and_share_type(self):
        self.creators.set_creator(
            self.repo_id, self.repo_id, 'user', 'recipient@example.com', 'creator@example.com')
        self.creators.set_creator(self.repo_id, self.shared_repo_id, 'group', 42, 'creator@example.com')
        expected = {(self.shared_repo_id, 'group', '42'): 'creator@example.com'}
        self.assertEqual(self.creators.get_creator_map([self.shared_repo_id]), expected)
        self.assertEqual(self.creators.get_creator_map([self.repo_id, self.shared_repo_id], 'group'), expected)
        self.creators.delete_creator(self.shared_repo_id, 'group', 42)
        self.assertEqual(self.creators.get_creator_map([self.shared_repo_id]), {})

    def test_repo_deleted_removes_root_and_folder_creators(self):
        self.creators.set_creator(
            self.repo_id, self.repo_id, 'user', 'recipient@example.com', 'creator@example.com')
        self.creators.set_creator(self.repo_id, self.shared_repo_id, 'group', 42, 'creator@example.com')
        other_repo_id = str(uuid4())
        self.creators.set_creator(other_repo_id, other_repo_id, 'group', 42, 'creator@example.com')

        # Disable the unrelated activity logging receiver.
        if repo_deleted.disconnect(repo_deleted_cb):
            self.addCleanup(repo_deleted.connect, repo_deleted_cb)
        repo_deleted.send(sender=None, repo_id=self.repo_id)

        self.assertFalse(self.creators.filter(origin_repo_id=self.repo_id).exists())
        self.assertTrue(self.creators.filter(origin_repo_id=other_repo_id).exists())

    def test_org_deleted_removes_only_creators_in_that_org(self):
        self.creators.set_creator(
            self.repo_id, self.repo_id, 'user', 'recipient@example.com', 'creator@example.com', org_id=12)
        self.creators.set_creator(
            self.repo_id, self.shared_repo_id, 'group', 42, 'creator@example.com', org_id=12)
        other_repo_id = str(uuid4())
        self.creators.set_creator(
            other_repo_id, other_repo_id, 'group', 42, 'creator@example.com', org_id=13)
        personal_repo_id = str(uuid4())
        self.creators.set_creator(
            personal_repo_id, personal_repo_id, 'group', 42, 'creator@example.com')

        org_deleted.send(sender=None, org_id=12)

        self.assertFalse(self.creators.filter(org_id=12).exists())
        self.assertTrue(self.creators.filter(shared_repo_id=other_repo_id, org_id=13).exists())
        self.assertTrue(self.creators.filter(shared_repo_id=personal_repo_id, org_id=-1).exists())

    @patch('seahub.utils.SeafileDB')
    @patch.object(seafile_api, 'set_repo_owner')
    @patch.object(seafile_api, 'get_repo_owner', return_value='creator@example.com')
    def test_transfer_repo_retains_or_removes_creators_with_shares(self, get_owner, set_owner, db_api):
        self.creators.set_creator(
            self.repo_id, self.repo_id, 'user', 'recipient@example.com', 'creator@example.com')
        self.creators.set_creator(self.repo_id, self.shared_repo_id, 'group', 42, 'creator@example.com')

        transfer_repo(self.repo_id, 'new-owner@example.com', is_share=True)
        db_api.return_value.set_repo_owner.assert_called_once_with(self.repo_id, 'new-owner@example.com', None)
        self.assertEqual(self.creators.get_creator_map([self.repo_id, self.shared_repo_id]), {
            (self.repo_id, 'user', 'recipient@example.com'): 'creator@example.com',
            (self.shared_repo_id, 'group', '42'): 'creator@example.com',
        })

        get_owner.return_value = 'new-owner@example.com'
        transfer_repo(self.repo_id, 'another-owner@example.com', is_share=False)
        set_owner.assert_called_once_with(self.repo_id, 'another-owner@example.com')
        self.assertFalse(self.creators.filter(origin_repo_id=self.repo_id).exists())
