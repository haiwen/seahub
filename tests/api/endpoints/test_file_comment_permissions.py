from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from rest_framework.test import APIRequestFactory, force_authenticate

from seahub.api2.endpoints import file_comments


class FileCommentPermissionsTest(TestCase):
    def setUp(self):
        self.mapping = SimpleNamespace(repo_id='source', parent_path='/shared/docs',
                                       filename='file.sdoc', is_dir=False)
        self.repo = SimpleNamespace(is_virtual=False)
        self.request = SimpleNamespace(user=SimpleNamespace(username='reader@example.com'))
        self.view = SimpleNamespace(kwargs={
            'repo_id': 'source', 'file_uuid': 'aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee',
        })
        self.permission = file_comments.IsCommentedFileAccessible()
        for name in ('FileUUIDMap', 'seafile_api', 'check_folder_permission'):
            patcher = patch.object(file_comments, name)
            setattr(self, name, patcher.start())
            self.addCleanup(patcher.stop)
        self.FileUUIDMap.objects.get_fileuuidmap_by_uuid.return_value = self.mapping
        self.seafile_api.get_repo.return_value = self.repo
        self.seafile_api.get_file_id_by_path.return_value = 'file-id'
        self.check_folder_permission.return_value = 'r'

    def is_allowed(self):
        return self.permission.has_permission(self.request, self.view)

    def test_authorized_file_is_checked_by_path(self):
        self.assertTrue(self.is_allowed())
        self.check_folder_permission.assert_called_once_with(
            self.request, 'source', '/shared/docs/file.sdoc')

    def test_denied_path_is_not_read(self):
        self.check_folder_permission.return_value = None
        self.assertFalse(self.is_allowed())
        self.seafile_api.get_file_id_by_path.assert_not_called()

    def test_foreign_mapping_is_not_authorized(self):
        self.mapping.repo_id = 'foreign'
        self.assertFalse(self.is_allowed())
        self.check_folder_permission.assert_not_called()

    def test_shared_folder_can_authorize_a_file_within_its_root(self):
        self.repo.is_virtual = True
        self.repo.origin_repo_id = 'source'
        self.repo.origin_path = '/shared'
        self.view.kwargs['repo_id'] = 'virtual'
        self.assertTrue(self.is_allowed())
        self.check_folder_permission.assert_called_once_with(
            self.request, 'virtual', '/docs/file.sdoc')

    def test_shared_folder_cannot_authorize_a_sibling_path(self):
        self.repo.is_virtual = True
        self.repo.origin_repo_id = 'source'
        self.repo.origin_path = '/shared'
        self.view.kwargs['repo_id'] = 'virtual'
        self.mapping.parent_path = '/shared-other/docs'
        self.assertFalse(self.is_allowed())
        self.check_folder_permission.assert_not_called()

    def test_deleted_file_is_denied(self):
        self.seafile_api.get_file_id_by_path.return_value = None
        self.assertFalse(self.is_allowed())

    def test_all_comment_views_require_file_access(self):
        for view in (file_comments.FileCommentsView, file_comments.FileCommentView,
                     file_comments.FileCommentRepliesView, file_comments.FileCommentReplyView):
            self.assertIn(file_comments.IsCommentedFileAccessible, view.permission_classes)


class FileCommentAuthorPermissionsTest(TestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.file_uuid = 'aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee'
        self.author = 'author@example.com'
        self.reader = 'reader@example.com'
        self.comment = Mock(author=self.author, uuid=SimpleNamespace(
            uuid=self.file_uuid, repo_id='source'))
        self.reply = Mock(author=self.author)
        self.comment.to_dict.return_value = {}
        self.reply.to_dict.return_value = {}
        for name in ('FileComment', 'SeadocCommentReply', 'is_repo_admin', 'FileUUIDMap',
                     'seafile_api', 'check_folder_permission', 'send_comment_update_event',
                     'user_to_dict'):
            patcher = patch.object(file_comments, name)
            setattr(self, name, patcher.start())
            self.addCleanup(patcher.stop)
        self.FileComment.objects.get.return_value = self.comment
        self.FileComment.objects.filter.return_value.first.return_value = self.comment
        self.reply_query = self.SeadocCommentReply.objects.filter.return_value
        self.reply_query.first.return_value = self.reply
        self.is_repo_admin.return_value = False
        self.user_to_dict.return_value = {}
        self.FileUUIDMap.objects.get_fileuuidmap_by_uuid.return_value = SimpleNamespace(
            repo_id='source', parent_path='/shared', filename='file.sdoc', is_dir=False)
        self.seafile_api.get_repo.return_value = SimpleNamespace(
            is_virtual=True, origin_repo_id='source', origin_path='/shared')
        self.seafile_api.get_file_id_by_path.return_value = 'file-id'
        self.check_folder_permission.return_value = 'r'

    def dispatch(self, method, username, data=None, reply=False):
        request = getattr(self.factory, method)('/comments/', data=data, format='json')
        force_authenticate(request, SimpleNamespace(username=username, is_authenticated=True))
        kwargs = {'repo_id': 'virtual', 'file_uuid': self.file_uuid, 'comment_id': 1}
        view = file_comments.FileCommentView
        if reply:
            kwargs['reply_id'] = 2
            view = file_comments.FileCommentReplyView
        return view.as_view(throttle_classes=())(request, **kwargs)

    def test_readonly_author_can_edit_and_delete_own_comment_and_reply(self):
        self.assertEqual(self.dispatch('put', self.author, {'comment': 'updated'}).status_code, 200)
        self.assertEqual(self.dispatch('put', self.author, {'reply': 'updated'}, reply=True).status_code, 200)
        self.assertEqual(self.dispatch('delete', self.author, reply=True).status_code, 200)
        self.assertEqual(self.dispatch('delete', self.author).status_code, 200)
        self.comment.save.assert_called_once()
        self.reply.save.assert_called_once()
        self.comment.delete.assert_called_once()
        self.reply.delete.assert_called_once()
        self.is_repo_admin.assert_not_called()

    def test_reader_cannot_resolve_or_delete_another_authors_comments(self):
        self.assertEqual(self.dispatch('put', self.reader, {'resolved': 'true'}).status_code, 403)
        self.assertEqual(self.dispatch('delete', self.reader).status_code, 403)
        self.assertEqual(self.dispatch('delete', self.reader, reply=True).status_code, 403)
        self.comment.save.assert_not_called()
        self.comment.delete.assert_not_called()
        self.reply.delete.assert_not_called()
        self.reply_query.delete.assert_not_called()
        self.send_comment_update_event.assert_not_called()

    def test_admin_can_moderate_but_cannot_edit_another_authors_content(self):
        self.is_repo_admin.return_value = True
        data = {'comment': 'updated', 'resolved': 'true'}
        self.assertEqual(self.dispatch('put', self.reader, data).status_code, 403)
        self.assertEqual(self.dispatch('put', self.reader, {'reply': 'updated'}, reply=True).status_code, 403)
        self.comment.save.assert_not_called()
        self.reply.save.assert_not_called()
        self.send_comment_update_event.assert_not_called()

        self.assertEqual(self.dispatch('put', self.reader, {'resolved': 'true'}).status_code, 200)
        self.comment.save.assert_called_once_with(update_fields=['resolved'])
        self.assertEqual(self.dispatch('delete', self.reader, reply=True).status_code, 200)
        self.assertEqual(self.dispatch('delete', self.reader).status_code, 200)
        self.assertEqual(self.is_repo_admin.call_count, 3)
        for call in self.is_repo_admin.call_args_list:
            self.assertEqual(call.args, (self.reader, 'source'))
