# Copyright (c) 2012-2016 Seafile Ltd.
import os
import json
import logging
import posixpath
from datetime import datetime

from constance import config
from seaserv import seafile_api

from django.conf import settings
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import render
from django.utils.html import strip_spaces_between_tags
from django.utils.http import http_date
from django.urls import reverse

from seahub.constants import PERMISSION_READ
from seahub.tags.models import FileUUIDMap
from seahub.wiki2.models import Wiki2 as Wiki
from seahub.wiki2.models import Wiki2Publish, Wiki2Settings
from seahub.utils import get_file_type_and_ext, normalize_file_path, render_permission_error
from seahub.utils.file_types import SEADOC
from seahub.auth.decorators import login_required
from seahub.wiki2.utils import (check_wiki_permission, get_wiki_config,
                               WIKI_CONFIG_PATH, WIKI_CONFIG_FILE_NAME)
from seahub.views import get_seadoc_file_uuid
from seahub.utils.repo import get_repo_owner, is_repo_admin, list_user_admin_reops, parse_repo_perm
from seahub.settings import SEADOC_SERVER_URL
from seahub.seadoc.utils import gen_seadoc_access_token
from seahub.api2.endpoints.utils import sdoc_export_to_html, convert_file_token

# Get an instance of a logger
logger = logging.getLogger(__name__)

WIKI_COVER_LIST = {
    'wiki-cover-1.jpg',
    'wiki-cover-2.jpg',
    'wiki-cover-3.jpg',
    'wiki-cover-4.jpg',
    'wiki-cover-5.jpg',
    'wiki-cover-6.jpg',
    'wiki-cover-7.jpg',
    'wiki-cover-8.jpg',
    'wiki-cover-9.jpg',
}


def get_wiki_cover_url(page):
    cover_img_url = page.get('cover_img_url', '')
    if not cover_img_url:
        return ''

    if cover_img_url in WIKI_COVER_LIST:
        return '{}img/wiki/cover/{}'.format(settings.MEDIA_URL, cover_img_url)

    doc_uuid = page.get('docUuid', '')
    if not doc_uuid:
        return ''

    cover_name = cover_img_url[1:] if cover_img_url.startswith('/') else cover_img_url
    return '/api/v2.1/seadoc/download-image/{}/{}'.format(doc_uuid, cover_name)


@login_required
def wiki_view(request, wiki_id, page_id=None):
    """ edit wiki page. for wiki2
    """
    # get wiki object or 404
    wiki = Wiki.objects.get(wiki_id=wiki_id)
    if not wiki:
        raise Http404

    username = request.user.username
    repo_owner = get_repo_owner(request, wiki_id)
    wiki.owner = repo_owner

    file_path = ''

    if page_id:
        wiki_config = get_wiki_config(wiki.repo_id, username)
        pages = wiki_config.get('pages', [])
        page_info = next(filter(lambda t: t['id'] == page_id, pages), {})
        file_path = page_info.get('path', '')

    is_page = False
    if file_path:
        is_page = True

    # perm check
    permission = check_wiki_permission(wiki, username)
    if not check_wiki_permission(wiki, username):
        return render_permission_error(request, 'Permission denied.')

    latest_contributor = ''
    last_modified = 0
    file_type, ext = get_file_type_and_ext(posixpath.basename(file_path))
    repo_id = wiki.repo_id
    repo = seafile_api.get_repo(repo_id)
    if is_page and file_type == SEADOC:
        try:
            dirent = seafile_api.get_dirent_by_path(repo_id, file_path)
            if dirent:
                latest_contributor, last_modified = dirent.modifier, dirent.mtime
        except Exception as e:
            logger.warning(e)


    is_admin = is_repo_admin(username, repo_id)
    last_modified = datetime.fromtimestamp(last_modified)
    try:
        publish_config = Wiki2Publish.objects.get(repo_id=wiki.repo_id)
        publish_url = publish_config.publish_url
    except Wiki2Publish.DoesNotExist:
        publish_url = ''

    try:
        admin_repos = list_user_admin_reops(request)
    except Exception as e:
        logger.error(e)
        admin_repos = []

    display_repos = []
    for r in admin_repos:
        if r.get('encrypted'):
            continue
        display_repos.append(r)

    settings_obj = Wiki2Settings.objects.filter(wiki_id=wiki_id).first()
    if settings_obj:
        linked_repos = settings_obj.get_linked_repos()
        settings = {
            "enable_link_repos": bool(settings_obj.enable_link_repos),
            "linked_repos": linked_repos
        }
    else:
        wiki_settings = Wiki2Settings.objects.create(wiki_id=wiki_id, enable_link_repos=True)
        settings = {
            "enable_link_repos": bool(wiki_settings.enable_link_repos),
            "linked_repos": []
        }

    repos_json = json.dumps(display_repos)
    settings_json = json.dumps(settings)
    return render(request, "wiki/wiki_edit.html", {
        "wiki": wiki,
        "is_admin": is_admin,
        "file_path": file_path,
        "repo_name": repo.name if repo else '',
        "modifier": latest_contributor,
        "modify_time": last_modified,
        "seadoc_server_url": SEADOC_SERVER_URL,
        "permission": permission,
        "enable_user_clean_trash": config.ENABLE_USER_CLEAN_TRASH,
        "publish_url": publish_url,
        "repos": repos_json,
        "settings": settings_json
    })


def wiki_publish_view(request, publish_url, page_id=None):
    """ view wiki page. for wiki2
    1 permission
       All user
    """
    # get wiki_publish object or 404
    wiki_publish = Wiki2Publish.objects.filter(publish_url=publish_url).first()
    if not wiki_publish:
        raise Http404

    wiki_id = wiki_publish.repo_id
    wiki = Wiki.objects.get(wiki_id=wiki_id)
    if not wiki:
        raise Http404

    repo_owner = get_repo_owner(request, wiki_id)
    wiki.owner = repo_owner

    file_path = ''

    wiki_config = None
    try:
        wiki_config = get_wiki_config(wiki.repo_id, '', timeout=(3, 5))
    except Exception as e:
        logger.warning('Failed to read published wiki config %s: %s', wiki_id, e)

    pages = wiki_config.get('pages', []) if wiki_config else []
    page_info = next((page for page in pages if page['id'] == page_id), {})
    file_path = page_info.get('path', '')

    # Match the React viewer: it only opens pages when page navigation exists.
    navigation = wiki_config.get('navigation', []) if wiki_config else []
    page_navigation = [item for item in navigation if item.get('type') == 'page']
    react_page = {}
    if page_navigation:
        react_page = page_info or next(
            (page for page in pages if page['id'] == page_navigation[0].get('id')), {})

    is_page = False
    if file_path:
        is_page = True

    latest_contributor = ''
    last_modified = 0
    config_last_modified = 0
    if wiki_config is not None:
        try:
            config_path = posixpath.join(WIKI_CONFIG_PATH, WIKI_CONFIG_FILE_NAME)
            config_dirent = seafile_api.get_dirent_by_path(wiki.repo_id, config_path)
            if config_dirent:
                config_last_modified = config_dirent.mtime
        except Exception as e:
            logger.warning(e)
    file_type, ext = get_file_type_and_ext(posixpath.basename(file_path))
    repo = seafile_api.get_repo(wiki.repo_id)
    if is_page and file_type == SEADOC:
        try:
            dirent = seafile_api.get_dirent_by_path(wiki.repo_id, file_path)
            if dirent:
                latest_contributor = dirent.modifier
                last_modified = dirent.mtime
        except Exception as e:
            logger.warning(e)

    # update visit_count
    try:
        current_count = wiki_publish.visit_count
        wiki_publish.visit_count = current_count + 1
        wiki_publish.save()
    except Exception as e:
        logger.warning(e)

    template_name = 'wiki/wiki_publish.html'
    render_context = {
        "wiki": wiki,
        "file_path": file_path,
        "repo_name": repo.name if repo else '',
        "modifier": latest_contributor,
        "modify_time": datetime.fromtimestamp(last_modified),
        "seadoc_server_url": SEADOC_SERVER_URL,
        "permission": 'public',
        "publish_url": publish_url,
        "wiki_repo_name": wiki.name,
        "wiki_title": react_page.get('name', ''),
    }

    if not wiki_publish.enable_server_render or wiki_config is None:
        response = render(request, template_name, render_context)
        response['Last-Modified'] = http_date(max(last_modified, config_last_modified))
        return response

    # server-side rendering of sdoc → HTML
    try:
        if not pages:
            response = render(request, template_name, render_context)
            response['Last-Modified'] = http_date(max(last_modified, config_last_modified))
            return response

        navigation = wiki_config.get('navigation', [])
        first_navigation_id = navigation[0].get('id') if navigation else None

        if not page_id:
            page_id = first_navigation_id or pages[0]['id']

        page_info = next(filter(lambda t: t['id'] == page_id, pages), {})
        if not page_info:
            if first_navigation_id:
                page_id = first_navigation_id
                page_info = next(filter(lambda t: t['id'] == page_id, pages), {})

            if not page_info:
                page_id = pages[0]['id']
                page_info = pages[0]

        file_path = page_info.get('path', '')
        wiki_title = page_info.get('name', '')
        page_map = {page['id']: page for page in pages}
        current_page = page_map.get(page_id, {})
        wiki_pages = {}
        for page in pages:
            wiki_pages[page['id']] = {
                'name': page.get('name', ''),
                'icon': page.get('icon', ''),
                'cover_img_url': page.get('cover_img_url', ''),
                'docUuid': page.get('docUuid', ''),
            }

        def find_navigation_path(items, target_id):
            for nav_item in items:
                if nav_item.get('id') == target_id:
                    return [nav_item]

                children = nav_item.get('children') or []
                child_path = find_navigation_path(children, target_id)
                if child_path:
                    return [nav_item] + child_path

            return []

        current_path = find_navigation_path(navigation, page_id)
        current_path_ids = {item.get('id') for item in current_path}

        def normalize_navigation_item(item, depth=0):
            page = page_map.get(item.get('id'))
            if not page:
                return None

            children = []
            for child in item.get('children', []) or []:
                normalized_child = normalize_navigation_item(child, depth + 1)
                if normalized_child:
                    children.append(normalized_child)

            has_children = bool(children)
            normalized_item = {
                'id': item['id'],
                'type': item.get('type', 'page'),
                'name': page.get('name', ''),
                'icon': page.get('icon', ''),
                'path': page.get('path', ''),
                'locked': page.get('locked', False),
                'url': f"/wiki/publish/{publish_url}/{item['id']}/",
                'depth': depth,
                'has_children': has_children,
                'is_current': item['id'] == page_id,
                'is_expanded': item['id'] in current_path_ids and item['id'] != page_id,
            }

            if has_children or 'children' in item:
                normalized_item['children'] = children

            return normalized_item

        wiki_navigation = [
            item for item in
            (normalize_navigation_item(nav_item) for nav_item in navigation)
            if item
        ]

        wiki_breadcrumb = []
        for breadcrumb_item in current_path:
            page = page_map.get(breadcrumb_item.get('id'))
            if not page:
                continue

            wiki_breadcrumb.append({
                'id': breadcrumb_item['id'],
                'name': page.get('name', ''),
                'icon': page.get('icon', ''),
                'url': f"/wiki/publish/{publish_url}/{breadcrumb_item['id']}/",
                'has_children': bool(breadcrumb_item.get('children')),
            })

        file_id = seafile_api.get_file_id_by_path(wiki_id, file_path)
        src_type = 'sdoc'
        dst_type = 'html'
        filename = os.path.basename(file_path)
        doc_uuid = get_seadoc_file_uuid(repo, file_path)
        file_token = convert_file_token(wiki_id, file_id, filename, '', doc_uuid)

        def get_page_id_name_dict(wiki_config):
            page_id_name_dict = {}
            for page in wiki_config.get('pages', []):
                page_id_name_dict[page['id']] = page['name']
            return page_id_name_dict

        page_id_name_dict = get_page_id_name_dict(wiki_config)
        html_resp = sdoc_export_to_html(file_path, '', doc_uuid,
                                        file_token, src_type, dst_type,
                                        publish_url, page_id_name_dict)
        if not html_resp.ok:
            raise ValueError('converter returned non-success status {}'.format(html_resp.status_code))

        wiki_html = strip_spaces_between_tags(html_resp.content.decode('utf-8').strip())
        template_name = 'wiki/wiki_publish_ssr.html'
        render_context.update({
            "wiki_repo_name": wiki.name,
            "wiki_title": wiki_title,
            "wiki_html": wiki_html,
            "wiki_navigation": wiki_navigation,
            "wiki_breadcrumb": wiki_breadcrumb,
            "current_page": current_page,
            "current_page_cover_url": get_wiki_cover_url(current_page),
            "wiki_pages_json": json.dumps(wiki_pages),
        })
        response = render(request, template_name, render_context)
        response['Last-Modified'] = http_date(max(last_modified, config_last_modified))
        return response
    except Exception as e:
        logger.warning('SSR fallback for published wiki %s: %s', wiki_id, e)
        template_name = 'wiki/wiki_publish.html'
        render_context['wiki_title'] = react_page.get('name', '')
        response = render(request, template_name, render_context)
        response['Last-Modified'] = http_date(max(last_modified, config_last_modified))
        return response


@login_required
def wiki_history_view(request, wiki_id):
    """ view wiki history page. for wiki2
    """
    # get wiki object or 404
    wiki = Wiki.objects.get(wiki_id=wiki_id)
    if not wiki:
        raise Http404

    username = request.user.username
    repo_owner = get_repo_owner(request, wiki_id)
    wiki.owner = repo_owner

    # perm check
    if not check_wiki_permission(wiki, username):
        return render_permission_error(request, 'Permission denied.')

    page_id = request.GET.get('page_id')
    pages = get_wiki_config(wiki.repo_id, username).get('pages', []) if page_id else []
    page_info = next((page for page in pages if page.get('id') == page_id), {})
    path = page_info.get('path')
    if not isinstance(path, str) or not path:
        raise Http404

    repo_id = wiki.repo_id
    repo = seafile_api.get_repo(repo_id)
    filePath = normalize_file_path(posixpath.normpath('/' + path.lstrip('/')))
    filename = posixpath.basename(filePath)
    permission = seafile_api.check_permission_by_path(repo_id, filePath, username)
    if not permission or not parse_repo_perm(permission).can_preview:
        return render_permission_error(request, 'Permission denied.')

    uuid_map = FileUUIDMap.objects.get_fileuuidmap_by_path(
        repo_id, posixpath.dirname(filePath), filename, is_dir=False)
    if not uuid_map or str(uuid_map.uuid) != page_info.get('docUuid'):
        raise Http404
    file_uuid = str(uuid_map.uuid)
    file_name = page_info['name']
    wiki_config = json.dumps(page_info)

    return render(request, "wiki/wiki_file_revisions.html", {
        'repo': repo,
        "wiki_config": wiki_config,
        "file_uuid": file_uuid,
        "file_name": file_name,
        "filePath": filePath,
        'assets_url': '/api/v2.1/seadoc/download-image/' + file_uuid,
        "seadoc_access_token": gen_seadoc_access_token(file_uuid, file_name, username, permission=PERMISSION_READ),
        "seadoc_server_url": SEADOC_SERVER_URL
    })


@login_required
def wiki_search_result_view(request, wiki_id, doc_uuid):
    """Redirect /wikis/<wiki_id>/<doc_uuid>/ to /wikis/<wiki_id>/<page_id>/
    by looking up doc_uuid in wiki config.
    """
    wiki = Wiki.objects.get(wiki_id=wiki_id)
    if not wiki:
        raise Http404

    username = request.user.username

    # perm check
    if not check_wiki_permission(wiki, username):
        return render_permission_error(request, 'Permission denied.')

    wiki_config = get_wiki_config(wiki.repo_id, username)
    pages = wiki_config.get('pages', [])

    page_id = None
    for page in pages:
        if page.get('docUuid') == doc_uuid:
            page_id = page.get('id')
            break
    if not page_id:
        raise Http404

    redirect_url = reverse('wiki', args=[wiki_id, page_id])
    return HttpResponseRedirect(redirect_url)
