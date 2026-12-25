import logging
import json
from constance import config
from dateutil.parser import isoparse
from dateutil.relativedelta import relativedelta
from django.db import DatabaseError
from django.utils import timezone
from django.utils.translation import gettext as _

from seahub.base.templatetags.seahub_tags import email2nickname, email2contact_email
from seahub.group.utils import is_group_admin
from seahub.constants import PERMISSION_ADMIN, PERMISSION_READ_WRITE, CUSTOM_PERMISSION_PREFIX, PERMISSION_INVISIBLE
from seahub.share.models import ExtraSharePermission, ExtraGroupsSharePermission, \
    CustomSharePermissions, RepoShareCreator
from seahub.utils import get_password_strength_level, is_valid_org_id, is_valid_password, normalize_cache_key, \
    normalize_dir_path, normalize_file_path
from seahub.utils.db_api import SeafileDB

import seaserv
from seaserv import seafile_api, ccnet_api

from django.core.cache import cache

logger = logging.getLogger(__name__)


SCOPE_ALL_USERS = 'all_users'
SCOPE_SPECIFIC_USERS = 'specific_users'
SCOPE_SPECIFIC_EMAILS = 'specific_emails'

VALID_SHARE_LINK_SCOPE = [
    SCOPE_ALL_USERS,
    SCOPE_SPECIFIC_USERS,
    SCOPE_SPECIFIC_EMAILS
]


def check_share_link_creator_permission(share_link, path, *, operation):
    from seahub.utils.repo import parse_repo_perm

    permission = seafile_api.check_permission_by_path(share_link.repo_id, path, share_link.username)
    if not permission or permission == PERMISSION_INVISIBLE:
        return False
    if operation == 'upload':
        # Match the write permission required to create an upload-enabled share link.
        return permission == PERMISSION_READ_WRITE
    if operation == 'download':
        return parse_repo_perm(permission).can_download
    if operation == 'view':
        return parse_repo_perm(permission).can_preview
    return False


def resolve_share_link_relative_path(share_path, relative_path):
    """Resolve a URL path relative to a shared directory without leaving it."""
    if not isinstance(relative_path, str) or '\\' in relative_path or '\0' in relative_path:
        return None
    components = relative_path.split('/')
    if any(part in ('.', '..') for part in components):
        return None
    return '/' + '/'.join(part for part in share_path.split('/') + components if part)


def normalize_custom_permission_name(permission):
    try:
        if CUSTOM_PERMISSION_PREFIX in permission:
            permission = permission.split('-')[1]
        CustomSharePermissions.objects.get(id=int(permission))
    except Exception as e:
        logger.warning(e)
        return None
    return CUSTOM_PERMISSION_PREFIX + '-' + str(permission)


def is_repo_admin(username, repo_id, raise_on_error=False):

    try:
        repo_owner = seafile_api.get_repo_owner(repo_id)
        is_org = False
        if not repo_owner:
            repo_owner = seafile_api.get_org_repo_owner(repo_id)
            is_org = bool(repo_owner)
    except Exception as e:
        logger.error(e)
        if raise_on_error:
            raise
        return False

    if not repo_owner:
        logger.error('repo %s owner is None' % repo_id)
        return False

    # repo owner
    if username == repo_owner:
        return True

    # user is department admin
    if '@seafile_group' in repo_owner:
        # is group owned repo
        group_id = int(repo_owner.split('@')[0])
        if is_group_admin(group_id, username):
            return True

    # repo is shared with user with admin permission
    try:
        user_share_permission = ExtraSharePermission.objects. \
            get_user_permission(repo_id, username)
        if user_share_permission == PERMISSION_ADMIN and \
                seafile_api.get_shared_repo_by_path(repo_id, None, username, is_org):
            return True

        # get all groups that repo is shared with with admin permission
        group_ids = ExtraGroupsSharePermission.objects.get_admin_groups_by_repo(repo_id)
        for group_id in group_ids:
            if is_group_admin(group_id, username) and \
                    seafile_api.get_group_shared_repo_by_path(repo_id, None, group_id, is_org):
                return True
    except Exception as e:
        logger.error(e)
        if raise_on_error:
            raise
        return False

    return False


def get_shared_repo_id(repo_id, path, owner=None):
    if normalize_dir_path(path) == '/':
        return repo_id
    if owner:
        vrepo = seafile_api.get_virtual_repo(repo_id, normalize_file_path(path), owner)
        if vrepo:
            return vrepo.id
    return SeafileDB().get_virtual_repo_id(repo_id, path)


def record_share_creator(origin_repo_id, shared_repo_id, share_type, share_to, creator, org_id=None,
                         raise_on_error=False):
    if not (origin_repo_id and shared_repo_id and share_to and creator and share_type in ('user', 'group')):
        if raise_on_error:
            raise DatabaseError('Invalid share creator metadata.')
        return False
    try:
        RepoShareCreator.objects.set_creator(
            origin_repo_id, shared_repo_id, share_type, share_to, creator,
            org_id if is_valid_org_id(org_id) else -1)
    except DatabaseError:
        logger.exception('Failed to record share creator for library %s', shared_repo_id)
        if raise_on_error:
            raise
        return False
    return True


def delete_share_creator(repo_id, path, share_type, share_to, owner=None, shared_repo_id=None):
    if shared_repo_id is None:
        shared_repo_id = get_shared_repo_id(repo_id, path, owner)
    if shared_repo_id:
        RepoShareCreator.objects.delete_creator(shared_repo_id, share_type, share_to)


def build_creator_info(creator_email, nickname_cache=None, contact_email_cache=None):
    if not creator_email:
        return {'creator_email': '', 'creator_name': '', 'creator_contact_email': ''}

    if nickname_cache is None:
        nickname_cache = {}
    if contact_email_cache is None:
        contact_email_cache = {}
    if creator_email not in nickname_cache:
        nickname_cache[creator_email] = email2nickname(creator_email)
    if creator_email not in contact_email_cache:
        contact_email_cache[creator_email] = email2contact_email(creator_email)
    return {
        'creator_email': creator_email,
        'creator_name': nickname_cache[creator_email],
        'creator_contact_email': contact_email_cache[creator_email],
    }


def share_dir_to_user(repo, path, owner, share_from, share_to, permission, org_id=None):
    # Share  repo or subdir with user with permission(r, rw, admin).
    extra_share_permission = ''
    if permission == PERMISSION_ADMIN:
        extra_share_permission = permission
        permission = PERMISSION_READ_WRITE

    shared_repo_id = repo.repo_id
    if is_valid_org_id(org_id):
        if path == '/':
            seaserv.seafserv_threaded_rpc.org_add_share(org_id, repo.repo_id, 
                                                        owner, share_to, 
                                                        permission)
        else:
            shared_repo_id = seafile_api.org_share_subdir_to_user(
                org_id, repo.repo_id, path, owner, share_to, permission)
    else:
        if path == '/':
            seafile_api.share_repo(repo.repo_id, owner, share_to, permission)
        else:
            shared_repo_id = seafile_api.share_subdir_to_user(
                repo.repo_id, path, owner, share_to, permission)
    try:
        record_share_creator(
            repo.repo_id, shared_repo_id, 'user', share_to, share_from or owner, org_id,
            raise_on_error=True)
    except DatabaseError:
        rollback_failed = False
        try:
            if is_valid_org_id(org_id):
                if path == '/':
                    seaserv.seafserv_threaded_rpc.org_remove_share(org_id, repo.repo_id, owner, share_to)
                else:
                    seafile_api.org_unshare_subdir_for_user(org_id, repo.repo_id, path, owner, share_to)
            else:
                if path == '/':
                    seafile_api.remove_share(repo.repo_id, owner, share_to)
                else:
                    seafile_api.unshare_subdir_for_user(repo.repo_id, path, owner, share_to)
        except Exception:
            rollback_failed = True
            logger.exception('Failed to rollback user share for library %s', repo.repo_id)
        if rollback_failed:
            err = DatabaseError('Share created, but failed to save share creator and rollback.')
            err.public_msg = 'Share was created, but failed to save share creator.'
            raise err
        raise
    if path == '/' and extra_share_permission == PERMISSION_ADMIN:
        ExtraSharePermission.objects.create_share_permission(repo.repo_id, share_to, extra_share_permission)

    return True

def share_dir_to_group(repo, path, owner, share_from, gid, permission, org_id=None):
    # Share  repo or subdir with group with permission(r, rw, admin).
    extra_share_permission = ''
    if permission == PERMISSION_ADMIN:
        extra_share_permission = permission
        permission = PERMISSION_READ_WRITE

    shared_repo_id = repo.repo_id
    if is_valid_org_id(org_id):
        if path == '/':
            seafile_api.add_org_group_repo(repo.repo_id, org_id, gid, 
                                           owner, permission)
        else:
            shared_repo_id = seafile_api.org_share_subdir_to_group(
                org_id, repo.repo_id, path, owner, gid, permission)
    else:
        if path == '/':
            seafile_api.set_group_repo(repo.repo_id, gid, owner, 
                                       permission)
        else:
            shared_repo_id = seafile_api.share_subdir_to_group(
                repo.repo_id, path, owner, gid, permission)
    try:
        record_share_creator(
            repo.repo_id, shared_repo_id, 'group', gid, share_from or owner, org_id,
            raise_on_error=True)
    except DatabaseError:
        rollback_failed = False
        try:
            if is_valid_org_id(org_id):
                if path == '/':
                    seafile_api.del_org_group_repo(repo.repo_id, org_id, gid)
                else:
                    seafile_api.org_unshare_subdir_for_group(org_id, repo.repo_id, path, owner, gid)
            else:
                if path == '/':
                    seafile_api.unset_group_repo(repo.repo_id, gid, owner)
                else:
                    seafile_api.unshare_subdir_for_group(repo.repo_id, path, owner, gid)
        except Exception:
            rollback_failed = True
            logger.exception('Failed to rollback group share for library %s', repo.repo_id)
        if rollback_failed:
            err = DatabaseError('Share created, but failed to save share creator and rollback.')
            err.public_msg = 'Share was created, but failed to save share creator.'
            raise err
        raise

    # add share permission if between is admin and is extra permission.
    if path == '/' and extra_share_permission == PERMISSION_ADMIN:
        ExtraGroupsSharePermission.objects.create_share_permission(repo.repo_id, gid, extra_share_permission)

    return True

def update_user_dir_permission(repo_id, path, owner, share_to, permission, org_id=None):
    # Update the user's permission(r, rw, admin) in the repo or subdir.
    extra_share_permission = ''
    if permission == PERMISSION_ADMIN:
        extra_share_permission = permission
        permission = PERMISSION_READ_WRITE

    if is_valid_org_id(org_id):
        if path == '/':
            seafile_api.org_set_share_permission(
                org_id, repo_id, owner, share_to, permission)
        else:
            seafile_api.org_update_share_subdir_perm_for_user(
                org_id, repo_id, path, owner, share_to, permission)
    else:
        if path == '/':
            seafile_api.set_share_permission(
                    repo_id, owner, share_to, permission)
        else:
            seafile_api.update_share_subdir_perm_for_user(
                    repo_id, path, owner, share_to, permission)

    if path == '/':
        ExtraSharePermission.objects.update_share_permission(repo_id, 
                                                             share_to, 
                                                             extra_share_permission)

def update_group_dir_permission(repo_id, path, owner, gid, permission, org_id=None):
    # Update the group's permission(r, rw, admin) in the repo or subdir.
    extra_share_permission = ''
    if permission == PERMISSION_ADMIN:
        extra_share_permission = permission
        permission = PERMISSION_READ_WRITE

    if is_valid_org_id(org_id):
        if path == '/':
            seaserv.seafserv_threaded_rpc.set_org_group_repo_permission(
                    org_id, gid, repo_id, permission)
        else:
            seafile_api.org_update_share_subdir_perm_for_group(
                    org_id, repo_id, path, owner, gid, permission)
    else:
        if path == '/':
            seafile_api.set_group_repo_permission(gid, repo_id, permission)
        else:
            seafile_api.update_share_subdir_perm_for_group(
                    repo_id, path, owner, gid, permission)

    # update extra share permission if updated is repo
    if path == '/':
        ExtraGroupsSharePermission.objects.update_share_permission(repo_id, 
                                                                   gid, 
                                                                   extra_share_permission)

def check_user_share_out_permission(repo_id, path, share_to, is_org=False):
    # Return the permission you share to others.
    path = None if path == '/' else path
    repo = seafile_api.get_shared_repo_by_path(repo_id, path, share_to, is_org)
    if not repo:
        return None

    permission = repo.permission
    if path is None:
        extra_permission = ExtraSharePermission.objects.get_user_permission(repo_id, share_to)
        permission = extra_permission if extra_permission else repo.permission

    return permission

def check_user_share_in_permission(repo_id, share_to, is_org=False):
    # Return the permission to share to you.
    repo = seafile_api.get_shared_repo_by_path(repo_id, None, share_to, is_org)
    if not repo:
        return None

    extra_permission = ExtraSharePermission.objects.get_user_permission(repo_id, share_to)
    return extra_permission if extra_permission else repo.permission

def check_group_share_out_permission(repo_id, path, group_id, is_org=False):
    # Return the permission that share to other's group.
    path = None if path == '/' else path
    repo = seafile_api.get_group_shared_repo_by_path(repo_id, path, group_id, is_org)

    if not repo:
        return None

    permission = repo.permission
    if path is None:
        extra_permission = ExtraGroupsSharePermission.objects.get_group_permission(repo_id, group_id)
        permission = extra_permission if extra_permission else repo.permission

    return permission

def check_group_share_in_permission(repo_id, group_id, is_org=False):
    # Returns the permission to share the group you joined.
    repo = seafile_api.get_group_shared_repo_by_path(repo_id, None, group_id, is_org)

    if not repo:
        return None

    extra_permission = ExtraGroupsSharePermission.objects.get_group_permission(repo_id, group_id)
    return extra_permission if extra_permission else repo.permission

def has_shared_to_user(repo_id, path, username, org_id=None):
    if is_valid_org_id(org_id):
        # when calling seafile API to share authority related functions, change the username to repo owner.
        repo_owner = seafile_api.get_org_repo_owner(repo_id)
        if path == '/':
            share_items = seafile_api.list_org_repo_shared_to(org_id,
                                                              repo_owner,
                                                              repo_id)
        else:
            share_items = seafile_api.get_org_shared_users_for_subdir(org_id,
                                                                      repo_id,
                                                                      path,
                                                                      repo_owner)
    else:
        repo_owner = seafile_api.get_repo_owner(repo_id)
        if path == '/':
            share_items = seafile_api.list_repo_shared_to(repo_owner, repo_id)
        else:
            share_items = seafile_api.get_shared_users_for_subdir(repo_id,
                                                                  path, repo_owner)
    return username in [item.user for item in share_items]

def has_shared_to_group(repo_id, path, gid, org_id=None):
    if is_valid_org_id(org_id):
        # when calling seafile API to share authority related functions, change the username to repo owner.
        repo_owner = seafile_api.get_org_repo_owner(repo_id)
        if path == '/':
            share_items = seafile_api.list_org_repo_shared_group(org_id,
                    repo_owner, repo_id)
        else:
            share_items = seafile_api.get_org_shared_groups_for_subdir(org_id,
                    repo_id, path, repo_owner)
    else:
        repo_owner = seafile_api.get_repo_owner(repo_id)
        if path == '/':
            share_items = seafile_api.list_repo_shared_group_by_user(repo_owner, repo_id)
        else:
            share_items = seafile_api.get_shared_groups_for_subdir(repo_id,
                                                                   path, repo_owner)

    return gid in [item.group_id for item in share_items]


def validate_link_password(password):
    if password is None or password == '':
        if config.SHARE_LINK_FORCE_USE_PASSWORD:
            raise ValueError(_('Password is required.'))
        return None

    if not isinstance(password, str):
        raise ValueError('password invalid.')
    if len(password) < config.SHARE_LINK_PASSWORD_MIN_LENGTH:
        raise ValueError(_('Password is too short.'))
    if get_password_strength_level(password) < config.SHARE_LINK_PASSWORD_STRENGTH_LEVEL:
        raise ValueError(_('Password is too weak.'))
    if not is_valid_password(password):
        raise ValueError(_('Password can only contain number, upper letter, lower letter and other symbols.'))
    return password


def parse_link_expire_date(data, min_days, max_days, default_days=0):
    expire_days = data.get('expire_days')
    expiration_time = data.get('expiration_time')
    if expire_days not in (None, '') and expiration_time not in (None, ''):
        raise ValueError('Can not pass expire_days and expiration_time at the same time.')

    now = timezone.now()
    if expire_days not in (None, ''):
        try:
            days = int(str(expire_days))
        except ValueError:
            raise ValueError('expire_days invalid.')
        if days <= 0:
            raise ValueError('expire_days invalid.')
        if min_days > 0 and days < min_days:
            raise ValueError(_('Expire days should be greater or equal to %s') % min_days)
        if max_days > 0 and days > max_days:
            raise ValueError(_('Expire days should be less than or equal to %s') % max_days)
        try:
            return now + relativedelta(days=days)
        except OverflowError:
            raise ValueError('expire_days invalid.')

    if expiration_time in (None, ''):
        return now + relativedelta(days=default_days) if default_days > 0 else None

    try:
        expire_date = isoparse(expiration_time).astimezone(timezone.get_current_timezone())
    except (ValueError, TypeError, OverflowError):
        raise ValueError('expiration_time invalid. It should be in ISO format.')

    if timezone.is_naive(now):
        expire_date = expire_date.replace(tzinfo=None)
    else:
        now = timezone.localtime(now)
    earliest = (now + relativedelta(days=min_days)).replace(hour=0, minute=0, second=0, microsecond=0)
    latest = (now + relativedelta(days=max_days)).replace(hour=23, minute=59, second=59, microsecond=0)
    if min_days > 0 and expire_date < earliest:
        raise ValueError(_('Expiration time should be later than %s.') % earliest.strftime('%Y-%m-%d %H:%M:%S'))
    if max_days > 0 and expire_date > latest:
        raise ValueError(_('Expiration time should be earlier than %s.') % latest.strftime('%Y-%m-%d %H:%M:%S'))
    return expire_date


def check_share_link_user_access(share, username):
    if share.user_scope in [SCOPE_ALL_USERS, SCOPE_SPECIFIC_EMAILS]:
        return True
    if username == share.username:
        return True
    try:
        authed_details = json.loads(share.authed_details)
    except:
        authed_details = {}
    
    if share.user_scope == SCOPE_SPECIFIC_USERS:
        authed_users = authed_details.get('authed_users', [])
        if username in authed_users:
            return True
    
    return False


def check_invisible_folder(repo_id, username, org_id=None):
    seafile_db_api = SeafileDB()
    user_perms = seafile_db_api.get_share_to_user_folder_permission_by_username_and_repo_id(username, repo_id)
    exist_invisible_folder = False
    if PERMISSION_INVISIBLE in user_perms:
        exist_invisible_folder = True
    else:
        if org_id:
            user_groups = ccnet_api.get_org_groups_by_user(org_id, username, return_ancestors=True)
        else:
            user_groups = ccnet_api.get_groups(username, return_ancestors=True)
        group_ids = [group.id for group in user_groups]
        group_perms = seafile_db_api.get_share_to_group_folder_permission_by_group_ids_and_repo_id(group_ids, repo_id)
        
        if PERMISSION_INVISIBLE in group_perms:
            # Create a set of paths that have other permissions
            paths_with_other_perms = set()
            for perm, paths in user_perms.items():
                paths_with_other_perms.update(paths)
            
            # Check each invisible path from group permissions
            invisible_paths = group_perms[PERMISSION_INVISIBLE]
            for path in invisible_paths:
                if path not in paths_with_other_perms:
                    # Count permissions for this path
                    path_perm_count = sum(1 for perm_paths in group_perms.values() if path in perm_paths)
                    if path_perm_count == 1:  # Only has invisible permission
                        exist_invisible_folder = True
                        break

    return exist_invisible_folder
