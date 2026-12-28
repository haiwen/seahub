import logging

from rest_framework.authentication import SessionAuthentication
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import status

from seaserv import seafile_api, ccnet_api
from pysearpc import SearpcError

from seahub.organizations.models import OrgAdminSettings, DISABLE_ORG_USER_CLEAN_TRASH
from seahub.utils import is_valid_username
from seahub.utils.ccnet_db import CcnetDB
from seahub.utils.db_api import SeafileDB
from seahub.utils.timeutils import timestamp_to_isoformat_timestr
from seahub.api2.permissions import IsProVersion, IsOrgAdminUser
from seahub.api2.authentication import TokenAuthentication
from seahub.api2.throttling import UserRateThrottle
from seahub.api2.utils import api_error
from seahub.base.templatetags.seahub_tags import email2nickname
from seahub.group.utils import group_id_to_name

from seahub.api2.endpoints.admin.trash_libraries import parse_group_repo_owner
from seahub.api2.endpoints.group_owned_libraries import get_group_id_by_repo_owner
from constance import config

logger = logging.getLogger(__name__)

def get_trash_repo_info(repo):
    result = {}
    owner = repo.owner_id

    result['name'] = repo.repo_name
    result['id'] = repo.repo_id
    result['owner'] = owner
    result['owner_name'] = email2nickname(owner)
    result['delete_time'] = timestamp_to_isoformat_timestr(repo.del_time)

    if '@seafile_group' in owner:
        group_id = get_group_id_by_repo_owner(owner)
        result['group_name'] = group_id_to_name(group_id)

    return result


class OrgAdminTrashLibraries(APIView):

    authentication_classes = (TokenAuthentication, SessionAuthentication)
    throttle_classes = (UserRateThrottle,)
    permission_classes = (IsProVersion, IsOrgAdminUser )

    def get(self, request, org_id):
        """ List deleted repos (by team admin)

        Permission checking:
        1. only admin can perform this action.
        """

        org_id = int(org_id)
        # list by page
        try:
            current_page = int(request.GET.get('page', '1'))
            per_page = int(request.GET.get('per_page', '100'))
        except ValueError:
            current_page = 1
            per_page = 100

        start = (current_page - 1) * per_page
        limit = per_page + 1

        try:
            db_api = SeafileDB()
            repos_all = db_api.get_org_trash_repo_list(int(org_id), start, limit)
        except Exception as e:
            logger.error(e)
            error_msg = 'Internal Server Error'
            return api_error(status.HTTP_500_INTERNAL_SERVER_ERROR, error_msg)
        if len(repos_all) > per_page:
            repos_all = repos_all[:per_page]
            has_next_page = True
        else:
            has_next_page = False

        return_results = []
        for repo in repos_all:
            repo_info = get_trash_repo_info(repo)
            return_results.append(repo_info)

        page_info = {
            'has_next_page': has_next_page,
            'current_page': current_page
        }

        return Response({"page_info": page_info, "repos": return_results})

    def delete(self, request, org_id):
        """ clean all deleted org libraries(by team admin)

        Permission checking:
        1. only org admin can perform this action.
        """

        org_id = int(org_id)
        if not config.ENABLE_USER_CLEAN_TRASH:
            error_msg = 'Permission denied.'
            return api_error(status.HTTP_403_FORBIDDEN, error_msg)


        if org_id and org_id > 0:
            disable_clean_trash = OrgAdminSettings.objects.filter(org_id=org_id, key=DISABLE_ORG_USER_CLEAN_TRASH).first()
            if (disable_clean_trash is not None) and int(disable_clean_trash.value):
                error_msg = 'Permission denied.'
                return api_error(status.HTTP_403_FORBIDDEN, error_msg)
        
        try:
            
            db_api = SeafileDB()
            db_api.empty_org_repo_trash(int(org_id))
        except Exception as e:
            logger.error(e)
            error_msg = 'Internal Server Error'
            return api_error(status.HTTP_500_INTERNAL_SERVER_ERROR, error_msg)

        return Response({'success': True})

class OrgAdminTrashLibrary(APIView):

    authentication_classes = (TokenAuthentication, SessionAuthentication)
    throttle_classes = (UserRateThrottle,)
    permission_classes = (IsProVersion, IsOrgAdminUser )

    def put(self, request, org_id, repo_id):
        """ restore a deleted library

        Permission checking:
        1. only org admin can perform this action.
        """

        org_id = int(org_id)
        try:
            db_api = SeafileDB()
            trash_repo = db_api.get_trash_repo_by_id(repo_id)
        except Exception as e:
            logger.error(e)
            error_msg = 'Internal Server Error'
            return api_error(status.HTTP_500_INTERNAL_SERVER_ERROR, error_msg)

        if not trash_repo:
            error_msg = "Library does not exist in trash."
            return api_error(status.HTTP_404_NOT_FOUND, error_msg)

        if trash_repo.org_id != org_id:
            return api_error(status.HTTP_403_FORBIDDEN, 'Permission denied.')

        owner = trash_repo.owner_id
        if not owner:
            logger.error('Trash library %s in org %s has empty owner_id.', repo_id, org_id)
            error_msg = 'Internal Server Error'
            return api_error(status.HTTP_500_INTERNAL_SERVER_ERROR, error_msg)

        try:
            ccnet_db = CcnetDB()
            group_id = parse_group_repo_owner(owner)
            if group_id is not None:
                group_org_info = ccnet_db.get_group_org_info(group_id)
                if group_org_info is None:
                    is_owner_deleted = True
                elif group_org_info[1] == org_id:
                    is_owner_deleted = False
                else:
                    logger.error(
                        'Trash library %s in org %s references existing group %s '
                        'belonging to org %r.',
                        repo_id, org_id, group_id, group_org_info[1]
                    )
                    return api_error(status.HTTP_403_FORBIDDEN, 'Permission denied.')
            else:
                # Check account existence via get_emailuser first (raises SearpcError on DB failure
                # and supports both EmailUser and LDAPUsers), then check org membership via SQL.
                user_exists = bool(ccnet_api.get_emailuser(owner))
                is_owner_deleted = (not user_exists) or (not ccnet_db.org_user_exists(org_id, owner))
        except Exception as e:
            logger.error(e)
            error_msg = 'Internal Server Error'
            return api_error(status.HTTP_500_INTERNAL_SERVER_ERROR, error_msg)

        try:
            if seafile_api.restore_repo_from_trash(repo_id) < 0:
                logger.error('Failed to restore library %s from trash in org %s.', repo_id, org_id)
                error_msg = 'Internal Server Error'
                return api_error(status.HTTP_500_INTERNAL_SERVER_ERROR, error_msg)
        except SearpcError as e:
            logger.error(e)
            error_msg = 'Internal Server Error'
            return api_error(status.HTTP_500_INTERNAL_SERVER_ERROR, error_msg)

        if is_owner_deleted:
            target_owner = request.user.username
            try:
                if seafile_api.set_org_repo_owner(org_id, repo_id, target_owner) < 0:
                    logger.error(
                        'Restored org library %s (org_id=%s, orig_owner=%s), '
                        'but failed to reassign owner to %s.',
                        repo_id, org_id, owner, target_owner
                    )
                    error_msg = 'Internal Server Error'
                    return api_error(status.HTTP_500_INTERNAL_SERVER_ERROR, error_msg)
            except SearpcError as e:
                logger.error(
                    'Restored org library %s (org_id=%s, orig_owner=%s), '
                    'but failed to reassign owner to %s: %s',
                    repo_id, org_id, owner, target_owner, e
                )
                error_msg = 'Internal Server Error'
                return api_error(status.HTTP_500_INTERNAL_SERVER_ERROR, error_msg)

        return Response({'success': True})

    def delete(self, request, org_id, repo_id):
        """ permanently delete a deleted library

        Permission checking:
        1. only org admin can perform this action.
        """
        org_id = int(org_id)
        try:
            db_api = SeafileDB()
            trash_repo = db_api.get_trash_repo_by_id(repo_id)
        except Exception as e:
            logger.error(e)
            error_msg = 'Internal Server Error'
            return api_error(status.HTTP_500_INTERNAL_SERVER_ERROR, error_msg)

        if not trash_repo:
            error_msg = "Library does not exist in trash."
            return api_error(status.HTTP_404_NOT_FOUND, error_msg)

        if trash_repo.org_id != org_id:
            return api_error(status.HTTP_403_FORBIDDEN, 'Permission denied.')

        try:
            seafile_api.del_repo_from_trash(repo_id)
        except SearpcError as e:
            logger.error(e)
            error_msg = 'Internal Server Error'
            return api_error(status.HTTP_500_INTERNAL_SERVER_ERROR, error_msg)

        return Response({'success': True})