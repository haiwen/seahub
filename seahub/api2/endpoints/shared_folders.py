# Copyright (c) 2012-2016 Seafile Ltd.
import logging
import os

from django.db.models import F

from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import status

import seaserv
from seaserv import seafile_api, ccnet_api

from seahub.api2.utils import api_error
from seahub.api2.authentication import TokenAuthentication
from seahub.api2.throttling import UserRateThrottle
from seahub.organizations.views import is_org_repo
from seahub.profile.models import Profile
from seahub.utils import is_org_context
from seahub.utils.db_api import SeafileDB
from seahub.base.templatetags.seahub_tags import email2nickname
from seahub.share.models import CustomSharePermissions, RepoShareCreator
from seahub.share.utils import build_creator_info, delete_share_creator, is_repo_admin

logger = logging.getLogger(__name__)


def _get_live_folder_shares_via_rpc(candidates, origin_repos, is_org, org_id):
    """Fallback live share lookup via RPC when MySQL SeafileDB is unavailable (e.g. SQLite)."""
    live_shares = []
    owner_cache = {}
    vrepo_cache = {}
    queried = set()

    for candidate in candidates.values():
        origin_repo_id = candidate.origin_repo_id
        if origin_repo_id not in origin_repos:
            continue
        shared_repo_id = candidate.shared_repo_id
        if shared_repo_id not in vrepo_cache:
            vrepo_cache[shared_repo_id] = seafile_api.get_repo(shared_repo_id)
        vrepo = vrepo_cache[shared_repo_id]
        if not vrepo or not vrepo.is_virtual or vrepo.origin_repo_id != origin_repo_id:
            continue

        if origin_repo_id not in owner_cache:
            owner_cache[origin_repo_id] = (
                seafile_api.get_org_repo_owner(origin_repo_id) if is_org
                else seafile_api.get_repo_owner(origin_repo_id)
            )
        repo_owner = owner_cache[origin_repo_id]
        if not repo_owner:
            continue

        query_key = (shared_repo_id, candidate.share_type)
        if query_key in queried:
            continue
        queried.add(query_key)

        if candidate.share_type == 'user':
            items = (
                seafile_api.list_org_repo_shared_to(org_id, repo_owner, shared_repo_id) if is_org
                else seafile_api.list_repo_shared_to(repo_owner, shared_repo_id)
            )
            for item in items or []:
                live_shares.append({
                    'shared_repo_id': shared_repo_id,
                    'repo_id': origin_repo_id,
                    'path': vrepo.origin_path,
                    'share_type': 'user',
                    'share_to': item.user,
                    'permission': item.perm,
                })
        else:
            items = (
                seafile_api.list_org_repo_shared_group(org_id, repo_owner, shared_repo_id) if is_org
                else seafile_api.list_repo_shared_group_by_user(repo_owner, shared_repo_id)
            )
            for item in items or []:
                live_shares.append({
                    'shared_repo_id': shared_repo_id,
                    'repo_id': origin_repo_id,
                    'path': vrepo.origin_path,
                    'share_type': 'group',
                    'share_to': item.group_id,
                    'permission': item.perm,
                })

    return live_shares


class SharedFolders(APIView):

    authentication_classes = (TokenAuthentication, SessionAuthentication)
    permission_classes = (IsAuthenticated,)
    throttle_classes = (UserRateThrottle,)

    def get(self, request, format=None):
        """ List all shared out folders.

        Permission checking:
        1. all authenticated user can perform this action.
        """
        shared_repos = []
        username = request.user.username
        is_org = is_org_context(request)
        org_id = request.user.org.org_id if is_org else ''
        creator_org_id = org_id if is_org else -1

        try:
            if is_org:
                shared_repos += seafile_api.get_org_share_out_repo_list(org_id, username, -1, -1)
                shared_repos += seaserv.seafserv_threaded_rpc.get_org_group_repos_by_owner(org_id, username)
            else:
                shared_repos += seafile_api.get_share_out_repo_list(username, -1, -1)
                shared_repos += seafile_api.get_group_repos_by_owner(username)
        except Exception as e:
            logger.error(e)
            error_msg = 'Internal Server Error'
            return api_error(status.HTTP_500_INTERNAL_SERVER_ERROR, error_msg)

        shares = {}
        for repo in shared_repos:
            if not repo.is_virtual:
                continue

            share_type = 'user' if repo.share_type == 'personal' else 'group'
            share_to = repo.user if share_type == 'user' else repo.group_id
            key = (repo.repo_id, share_type, str(share_to).lower())
            shares[key] = {
                'repo_id': repo.origin_repo_id,
                'repo_name': repo.origin_repo_name,
                'path': repo.origin_path,
                'folder_name': repo.name,
                'share_to': share_to,
                'permission': repo.permission,
                'is_owner': True,
            }

        created_folder_shares = RepoShareCreator.objects.filter(
            creator=username.lower(), org_id=creator_org_id,
        ).exclude(shared_repo_id=F('origin_repo_id'))
        candidates = {}
        for share in created_folder_shares:
            key = (share.shared_repo_id, share.share_type, share.share_to.lower())
            if key not in shares:
                candidates[key] = share

        origin_repos = {}
        try:
            for repo_id in {share.origin_repo_id for share in candidates.values()}:
                repo = seafile_api.get_repo(repo_id)
                if not repo:
                    continue
                if is_org:
                    if not is_org_repo(org_id, repo_id):
                        continue
                elif not seafile_api.get_repo_owner(repo_id):
                    continue
                if not is_repo_admin(username, repo_id, raise_on_error=True):
                    continue
                origin_repos[repo_id] = repo
        except Exception as e:
            logger.error(e)
            error_msg = 'Internal Server Error'
            return api_error(status.HTTP_500_INTERNAL_SERVER_ERROR, error_msg)

        virtual_repo_ids = {share.shared_repo_id for share in candidates.values()
                            if share.origin_repo_id in origin_repos}
        owned_virtual_repo_ids = {key[0] for key in shares}
        creators = RepoShareCreator.objects.get_creator_map(owned_virtual_repo_ids)
        if virtual_repo_ids:
            try:
                seafile_db = SeafileDB()
                if seafile_db.db_name:
                    live_share_list = seafile_db.get_folder_shares_by_virtual_repo_ids(
                        virtual_repo_ids, org_id)
                else:
                    live_share_list = _get_live_folder_shares_via_rpc(
                        candidates, origin_repos, is_org, org_id)
            except Exception as e:
                logger.error(e)
                error_msg = 'Internal Server Error'
                return api_error(status.HTTP_500_INTERNAL_SERVER_ERROR, error_msg)
            live_shares = {
                (share['shared_repo_id'], share['share_type'], str(share['share_to']).lower()): share
                for share in live_share_list
            }
            for key, candidate in candidates.items():
                repo = origin_repos.get(candidate.origin_repo_id)
                share = live_shares.get(key)
                if not repo or not share or share['repo_id'] != candidate.origin_repo_id:
                    continue
                share['repo_name'] = repo.repo_name
                share['folder_name'] = os.path.basename(share['path'].rstrip('/'))
                share['is_owner'] = False
                shares[key] = share
                creators[key] = candidate.creator

        nickname_cache, contact_email_cache = {}, {}
        returned_result = []
        for key, share in shares.items():
            shared_repo_id, share_type, _ = key
            repo_id = share['repo_id']
            path = share['path']
            share_to = share['share_to']
            is_owner = share['is_owner']
            result = {}
            result['repo_id'] = repo_id
            result['repo_name'] = share['repo_name']
            result['path'] = path
            result['folder_name'] = share['folder_name']
            result['share_type'] = 'personal' if share_type == 'user' else 'group'
            result['share_permission'] = share['permission']
            result['is_owner'] = is_owner

            if share_type == 'user':
                result['user_name'] = email2nickname(share_to)
                result['user_email'] = share_to
                result['contact_email'] = Profile.objects.get_contact_email_by_user(share_to)
            else:
                group_id = int(share_to)
                group = ccnet_api.get_group(group_id)
                if not group:
                    if is_owner:
                        if is_org:
                            seafile_api.org_unshare_subdir_for_group(org_id, repo_id, path, username, group_id)
                        else:
                            seafile_api.unshare_subdir_for_group(repo_id, path, username, group_id)
                        delete_share_creator(repo_id, path, 'group', group_id, shared_repo_id=shared_repo_id)
                    continue

                result['group_id'] = group_id
                result['group_name'] = group.group_name

            result.update(build_creator_info(creators.get(key), nickname_cache, contact_email_cache))
            returned_result.append(result)

        repo_ids = {result['repo_id'] for result in returned_result}
        custom_permission_dict = {}
        if repo_ids:
            custom_permission_dict = {
                f'custom-{permission.id}': permission.name
                for permission in CustomSharePermissions.objects.filter(repo_id__in=repo_ids)
            }
        for result in returned_result:
            result['share_permission_name'] = custom_permission_dict.get(result['share_permission'], '')

        returned_result.sort(key=lambda result: (
            result['folder_name'], result['repo_name'], result['path'], result['repo_id'],
            result['share_type'], str(result.get('user_email', result.get('group_id', ''))),
        ))
        return Response(returned_result)
