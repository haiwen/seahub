from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.test import TestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from seahub.api2.endpoints import repo_tags, tag_filter_file
from seahub.constants import PERMISSION_READ_WRITE
from seahub.file_tags.models import FileTags
from seahub.repo_tags.models import RepoTags
from seahub.tags.models import FileUUIDMap


class RepoTagPermissionsTest(TestCase):
    def setUp(self):
        self.repo_id = str(uuid4())
        self.other_repo_id = str(uuid4())
        self.tag = RepoTags.objects.create(repo_id=self.repo_id, name='original', color='#112233')
        self.file_tag = FileTags.objects.create(repo_tag=self.tag, file_uuid=FileUUIDMap.objects.create(
            repo_id=self.repo_id, parent_path='/', filename='example.txt', is_dir=False,
        ))
        self.factory = APIRequestFactory()
        self.user = SimpleNamespace(username='editor@example.com', is_authenticated=True)
        self.update_data = {'name': 'renamed', 'color': '#445566'}

        for module in (repo_tags, tag_filter_file):
            patcher = patch.object(module, 'check_folder_permission', return_value=PERMISSION_READ_WRITE)
            patcher.start()
            self.addCleanup(patcher.stop)

        patcher = patch.object(tag_filter_file.seafile_api, 'get_repo', side_effect=lambda repo_id: (
            SimpleNamespace(id=repo_id, store_id=repo_id)
        ))
        patcher.start()
        self.addCleanup(patcher.stop)

    def dispatch(self, method, repo_id, data=None):
        request = getattr(self.factory, method)('/', data=data, format='json')
        force_authenticate(request, self.user)
        view = tag_filter_file.TaggedFilesView if method == 'get' else repo_tags.RepoTagView
        return view.as_view(throttle_classes=())(request, repo_id=repo_id, repo_tag_id=str(self.tag.pk))

    def test_tag_is_not_listed_under_another_repo(self):
        with patch.object(tag_filter_file, 'get_tagged_files') as get_tagged_files:
            response = self.dispatch('get', self.other_repo_id)
        self.assertEqual(response.status_code, 404)
        get_tagged_files.assert_not_called()

    def test_tag_cannot_be_updated_under_another_repo(self):
        response = self.dispatch('put', self.other_repo_id, self.update_data)
        self.assertEqual(response.status_code, 404)
        self.tag.refresh_from_db()
        self.assertEqual((self.tag.name, self.tag.color), ('original', '#112233'))

    def test_tag_cannot_be_deleted_under_another_repo(self):
        response = self.dispatch('delete', self.other_repo_id)
        self.assertEqual(response.status_code, 404)
        self.assertTrue(RepoTags.objects.filter(pk=self.tag.pk).exists())
        self.assertTrue(FileTags.objects.filter(pk=self.file_tag.pk).exists())

    def test_tag_can_be_listed_updated_and_deleted_in_its_own_repo(self):
        with patch.object(tag_filter_file.seafile_api, 'get_dirent_by_path', return_value=None):
            response = self.dispatch('get', self.repo_id)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['tagged_files'][0]['filename'], 'example.txt')

        response = self.dispatch('put', self.repo_id, self.update_data)
        self.assertEqual(response.status_code, 200)
        self.tag.refresh_from_db()
        self.assertEqual((self.tag.name, self.tag.color), ('renamed', '#445566'))

        response = self.dispatch('delete', self.repo_id)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(RepoTags.objects.filter(pk=self.tag.pk).exists())
