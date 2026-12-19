import React from 'react';
import { processor } from '@seafile/seafile-editor';
import PropTypes from 'prop-types';
import { gettext, siteRoot, mediaUrl, lang, enableBloxberg } from '@/utils/constants';
import dayjs from '@/utils/dayjs';
import { Utils } from '@/utils/utils';
import './index.css';

const propTypes = {
  noticeItem: PropTypes.object.isRequired,
  tr: PropTypes.any,
  onNoticeItemClick: PropTypes.func
};

const MSG_TYPE_ADD_USER_TO_GROUP = 'add_user_to_group';
const MSG_TYPE_REPO_SHARE = 'repo_share';
const MSG_TYPE_REPO_SHARE_TO_GROUP = 'repo_share_to_group';
const MSG_TYPE_REPO_TRANSFER = 'repo_transfer';
const MSG_TYPE_FILE_UPLOADED = 'file_uploaded';
const MSG_TYPE_FOLDER_UPLOADED = 'folder_uploaded';
const MSG_TYPE_FILE_COMMENT = 'file_comment';
const MSG_TYPE_REPO_MONITOR = 'repo_monitor';
const MSG_TYPE_DELETED_FILES = 'deleted_files';
const MSG_TYPE_SAML_SSO_FAILED = 'saml_sso_failed';
const MSG_TYPE_REPO_SHARE_PERM_CHANGE = 'repo_share_perm_change';
const MSG_TYPE_REPO_SHARE_PERM_DELETE = 'repo_share_perm_delete';
const MSG_TYPE_FACE_CLUSTER = 'face_cluster';
const MSG_TYPE_SEADOC_REPLY = 'reply';
const MSG_TYPE_SEADOC_COMMENT = 'comment';
const MSG_TYPE_REPO_ARCHIVED = 'repo_archived';
const MSG_TYPE_REPO_UNARCHIVED = 'repo_unarchived';
const MSG_TYPE_REPO_ARCHIVE_FAILED = 'repo_archive_failed';
const MSG_TYPE_REPO_UNARCHIVE_FAILED = 'repo_unarchive_failed';
const MSG_TYPE_WOPI_MENTION = 'wopi_mention';
const MSG_TYPE_BLOXBERG = 'bloxberg_msg';


class NoticeItem extends React.Component {

  generateNoticeInfo() {
    let noticeItem = this.props.noticeItem;
    let noticeType = noticeItem.type;
    let detail = noticeItem.detail;
    const { repo_id, repo_name } = detail;

    if (noticeType === MSG_TYPE_FILE_COMMENT) {
      let avatar_url = detail.author_avatar_url;
      let author = detail.author_name;
      let fileName = detail.file_name;
      let fileUrl = siteRoot + 'lib/' + repo_id + '/' + 'file' + detail.file_path;
      // 1. handle translate
      let notice = gettext('File {file_link} has a new comment from user {author}.');
      // 2. handle xss(cross-site scripting)
      notice = notice.replace('{file_link}', `{tagA}${fileName}{/tagA}`);
      notice = notice.replace('{author}', author);
      notice = Utils.HTMLescape(notice);
      // 3. add jump link
      notice = notice.replace('{tagA}', `<a href=${Utils.encodePath(fileUrl)}>`);
      notice = notice.replace('{/tagA}', '</a>');
      return { avatar_url, notice };
    }

    if (noticeType === MSG_TYPE_WOPI_MENTION) {
      let avatar_url = detail.from_user_avatar_url;
      let author = detail.from_user_name;
      let fileName = detail.file_name;
      let fileUrl = siteRoot + 'lib/' + repo_id + '/' + 'file' + detail.file_path;
      let notice = gettext('{author} mentioned you in {file_link}.');
      notice = notice.replace('{author}', author);
      notice = notice.replace('{file_link}', `{tagA}${fileName}{/tagA}`);
      notice = Utils.HTMLescape(notice);
      notice = notice.replace('{tagA}', `<a href=${Utils.encodePath(fileUrl)}>`);
      notice = notice.replace('{/tagA}', '</a>');
      return { avatar_url, notice, username: author };
    }

    if (noticeType === MSG_TYPE_ADD_USER_TO_GROUP) {
      let avatar_url = detail.group_staff_avatar_url;
      let groupStaff = detail.group_staff_name;
      // group name does not support special characters
      let userHref = siteRoot + 'profile/' + encodeURIComponent(detail.group_staff_email) + '/';
      let groupHref = siteRoot + 'group/' + detail.group_id + '/';
      let groupName = detail.group_name;
      let username = detail.group_staff_name;
      let notice = gettext('User {user_link} has added you to {group_link}');
      let userLink = '<a href=' + userHref + '>' + Utils.HTMLescape(groupStaff) + '</a>';
      let groupLink = '<a href=' + groupHref + '>' + Utils.HTMLescape(groupName) + '</a>';
      notice = notice.replace('{user_link}', userLink);
      notice = notice.replace('{group_link}', groupLink);
      return { avatar_url, notice, username };
    }

    if (noticeType === MSG_TYPE_REPO_SHARE) {
      let avatar_url = detail.share_from_user_avatar_url;
      let shareFrom = detail.share_from_user_name;
      let repoUrl = siteRoot + 'library/' + repo_id + '/' + repo_name + '/';
      let path = detail.path;
      let notice = '';
      // 1. handle translate
      if (path === '/') { // share repo
        notice = gettext('{share_from} has shared a library named {repo_link} with you.');
      } else { // share folder
        notice = gettext('{share_from} has shared a folder named {repo_link} with you.');
      }
      // 2. handle xss(cross-site scripting)
      notice = notice.replace('{share_from}', shareFrom);
      notice = notice.replace('{repo_link}', `{tagA}${repo_name}{/tagA}`);
      notice = Utils.HTMLescape(notice);
      // 3. add jump link
      notice = notice.replace('{tagA}', `<a href='${Utils.encodePath(repoUrl)}'>`);
      notice = notice.replace('{/tagA}', '</a>');
      return { avatar_url, notice, username: shareFrom };
    }

    if (noticeType === MSG_TYPE_REPO_SHARE_PERM_CHANGE) {
      let avatar_url = detail.share_from_user_avatar_url;
      let shareFrom = detail.share_from_user_name;
      let permission = detail.permission;
      let repoUrl = siteRoot + 'library/' + repo_id + '/' + repo_name + '/';
      let path = detail.path;
      let notice = '';
      // 1. handle translate
      if (path === '/') { // share repo
        notice = gettext('{share_from} has changed the permission of library {repo_link} to {permission}.');
      } else { // share folder
        notice = gettext('{share_from} has changed the permission of folder {repo_link} to {permission}.');
      }
      // 2. handle xss(cross-site scripting)
      notice = notice.replace('{share_from}', shareFrom);
      notice = notice.replace('{repo_link}', `{tagA}${repo_name}{/tagA}`);
      notice = notice.replace('{permission}', Utils.sharePerms(permission));
      notice = Utils.HTMLescape(notice);
      // 3. add jump link
      notice = notice.replace('{tagA}', `<a href='${Utils.encodePath(repoUrl)}'>`);
      notice = notice.replace('{/tagA}', '</a>');
      return { avatar_url, notice, username: shareFrom };
    }

    if (noticeType === MSG_TYPE_REPO_SHARE_PERM_DELETE) {
      let avatar_url = detail.share_from_user_avatar_url;
      let shareFrom = detail.share_from_user_name;
      let path = detail.path;
      let notice = '';
      // 1. handle translate
      if (path === '/') { // share repo
        notice = gettext('{share_from} has cancelled the sharing of library {repo_name}.');
      } else { // share folder
        notice = gettext('{share_from} has cancelled the sharing of folder {repo_name}.');
      }
      // 2. handle xss(cross-site scripting)
      notice = notice.replace('{share_from}', shareFrom);
      notice = notice.replace('{repo_name}', repo_name);
      notice = Utils.HTMLescape(notice);
      return { avatar_url, notice, username: shareFrom };
    }

    if (noticeType === MSG_TYPE_REPO_SHARE_TO_GROUP) {
      let avatar_url = detail.share_from_user_avatar_url;
      let shareFrom = detail.share_from_user_name;
      let repoUrl = siteRoot + 'library/' + repo_id + '/' + repo_name + '/';
      let groupUrl = siteRoot + 'group/' + detail.group_id + '/';
      let groupName = detail.group_name;
      let path = detail.path;
      let notice = '';
      // 1. handle translate
      if (path === '/') {
        notice = gettext('{share_from} has shared a library named {repo_link} with group {group_link}.');
      } else {
        notice = gettext('{share_from} has shared a folder named {repo_link} with group {group_link}.');
      }
      // 2. handle xss(cross-site scripting)
      notice = notice.replace('{share_from}', shareFrom);
      notice = notice.replace('{repo_link}', `{tagA}${repo_name}{/tagA}`);
      notice = notice.replace('{group_link}', `{tagB}${groupName}{/tagB}`);
      notice = Utils.HTMLescape(notice);
      // 3. add jump link
      notice = notice.replace('{tagA}', `<a href='${Utils.encodePath(repoUrl)}'>`);
      notice = notice.replace('{/tagA}', '</a>');
      notice = notice.replace('{tagB}', `<a href='${Utils.encodePath(groupUrl)}'>`);
      notice = notice.replace('{/tagB}', '</a>');
      return { avatar_url, notice, username: shareFrom };
    }

    if (noticeType === MSG_TYPE_REPO_TRANSFER) {
      let avatar_url = detail.transfer_from_user_avatar_url;
      let repoOwner = detail.transfer_from_user_name;
      let repoUrl = siteRoot + 'library/' + repo_id + '/' + repo_name + '/';
      // 1. handle translate
      let notice = gettext('{user} has transferred a library named {repo_link} to you.');
      // 2. handle xss(cross-site scripting)
      notice = notice.replace('{user}', repoOwner);
      notice = notice.replace('{repo_link}', `{tagA}${repo_name}{/tagA}`);
      notice = Utils.HTMLescape(notice);
      // 3. add jump link
      notice = notice.replace('{tagA}', `<a href=${Utils.encodePath(repoUrl)}>`);
      notice = notice.replace('{/tagA}', '</a>');
      return { avatar_url, notice, username: repoOwner };
    }

    if (noticeType === MSG_TYPE_FILE_UPLOADED) {
      let avatar_url = detail.uploaded_user_avatar_url;
      let fileName = detail.file_name;
      let fileLink = siteRoot + 'lib/' + repo_id + '/' + 'file' + detail.file_path;
      let folderName = detail.folder_name;
      let folderLink = siteRoot + 'library/' + repo_id + '/' + repo_name + detail.folder_path;
      let notice = '';
      if (repo_id) { // todo is repo exist ?
        // 1. handle translate
        notice = gettext('A file named {upload_file_link} is uploaded to {uploaded_link}.');
        // 2. handle xss(cross-site scripting)
        notice = notice.replace('{upload_file_link}', `{tagA}${fileName}{/tagA}`);
        notice = notice.replace('{uploaded_link}', `{tagB}${folderName}{/tagB}`);
        notice = Utils.HTMLescape(notice);
        // 3. add jump link
        notice = notice.replace('{tagA}', `<a href=${Utils.encodePath(fileLink)}>`);
        notice = notice.replace('{/tagA}', '</a>');
        notice = notice.replace('{tagB}', `<a href=${Utils.encodePath(folderLink)}>`);
        notice = notice.replace('{/tagB}', '</a>');
      } else {
        // 1. handle translate
        notice = gettext('A file named {upload_file_link} is uploaded.');
        // 2. handle xss(cross-site scripting)
        notice = notice.replace('{upload_file_link}', `${fileName}`);
        notice = Utils.HTMLescape(notice);
      }
      return { avatar_url, notice };
    }

    if (noticeType === MSG_TYPE_FOLDER_UPLOADED) {
      let avatar_url = detail.uploaded_user_avatar_url;
      let folderName = detail.folder_name;
      let folderLink = siteRoot + 'library/' + repo_id + '/' + repo_name + detail.folder_path;

      let parentDirName = detail.parent_dir_name;
      let parentDirLink = siteRoot + 'library/' + repo_id + '/' + repo_name + detail.parent_dir_path;
      let notice = '';
      if (repo_id) { // todo is repo exist ?
        // 1. handle translate
        notice = gettext('A folder named {upload_folder_link} is uploaded to {uploaded_link}.');

        // 2. handle xss(cross-site scripting)
        notice = notice.replace('{upload_folder_link}', `{tagA}${folderName}{/tagA}`);
        notice = notice.replace('{uploaded_link}', `{tagB}${parentDirName}{/tagB}`);
        notice = Utils.HTMLescape(notice);

        // 3. add jump link
        notice = notice.replace('{tagA}', `<a href=${Utils.encodePath(folderLink)}>`);
        notice = notice.replace('{/tagA}', '</a>');
        notice = notice.replace('{tagB}', `<a href=${Utils.encodePath(parentDirLink)}>`);
        notice = notice.replace('{/tagB}', '</a>');
      } else {
        // 1. handle translate
        notice = gettext('A folder named {upload_folder_link} is uploaded.');

        // 2. handle xss(cross-site scripting)
        notice = notice.replace('{upload_folder_link}', `${folderName}`);
        notice = Utils.HTMLescape(notice);
      }
      return { avatar_url, notice };
    }

    if (noticeType === MSG_TYPE_REPO_MONITOR) {
      const {
        op_user_avatar_url: avatar_url,
        op_user_email,
        op_user_name,
        op_type,
        obj_type,
        obj_path_list,
        old_obj_path_list
      } = detail;

      const userProfileURL = `${siteRoot}profile/${encodeURIComponent(op_user_email)}`;
      const userLink = `<a href=${userProfileURL} target="_blank">${Utils.HTMLescape(op_user_name)}</a>`;

      const repoURL = `${siteRoot}library/${repo_id}/${encodeURIComponent(repo_name)}/`;
      const repoLink = `<a href=${repoURL} target="_blank">${Utils.HTMLescape(repo_name)}</a>`;

      let notice = '';
      if (obj_type == 'file') {
        const fileName = Utils.getFileName(obj_path_list[0]);
        const fileURL = `${siteRoot}lib/${repo_id}/file${Utils.encodePath(obj_path_list[0])}`;
        const fileLink = `<a href=${fileURL} target="_blank">${Utils.HTMLescape(fileName)}</a>`;
        switch (op_type) {
          case 'create':
            notice = obj_path_list.length == 1 ? gettext('{user} created file {fileName} in library {libraryName}.') : gettext('{user} created file {fileName} and {fileCount} other file(s) in library {libraryName}.');
            break;
          case 'delete':
            notice = obj_path_list.length == 1 ? gettext('{user} deleted file {fileName} in library {libraryName}.') : gettext('{user} deleted file {fileName} and {fileCount} other file(s) in library {libraryName}.');
            notice = notice.replace('{fileName}', fileName);
            break;
          case 'recover':
            notice = gettext('{user} restored file {fileName} in library {libraryName}.');
            break;
          case 'rename':
            notice = gettext('{user} renamed file {oldFileName} to {fileName} in library {libraryName}.');
            notice = notice.replace('{oldFileName}', Utils.getFileName(old_obj_path_list[0]));
            break;
          case 'move':
            notice = obj_path_list.length == 1 ? gettext('{user} moved file {fileName} in library {libraryName}.') : gettext('{user} moved file {fileName} and {fileCount} other file(s) in library {libraryName}.');
            break;
          case 'edit':
            notice = gettext('{user} updated file {fileName} in library {libraryName}.');
            break;
          // no default
        }
        notice = notice.replace('{fileName}', fileLink);
        notice = notice.replace('{fileCount}', obj_path_list.length - 1);
      } else { // dir
        const folderName = Utils.getFolderName(obj_path_list[0]);
        const folderURL = `${siteRoot}library/${repo_id}/${encodeURIComponent(repo_name)}${Utils.encodePath(obj_path_list[0])}`;
        const folderLink = `<a href=${folderURL} target="_blank">${Utils.HTMLescape(folderName)}</a>`;
        switch (detail.op_type) {
          case 'create':
            notice = obj_path_list.length == 1 ? gettext('{user} created folder {folderName} in library {libraryName}.') : gettext('{user} created folder {folderName} and {folderCount} other folder(s) in library {libraryName}.');
            break;
          case 'delete':
            notice = obj_path_list.length == 1 ? gettext('{user} deleted folder {folderName} in library {libraryName}.') : gettext('{user} deleted folder {folderName} and {folderCount} other folder(s) in library {libraryName}.');
            notice = notice.replace('{folderName}', folderName);
            break;
          case 'recover':
            notice = gettext('{user} restored folder {folderName} in library {libraryName}.');
            break;
          case 'rename':
            notice = gettext('{user} renamed folder {oldFolderName} to {folderName} in library {libraryName}.');
            notice = notice.replace('{oldFolderName}', Utils.getFolderName(old_obj_path_list[0]));
            break;
          case 'move':
            notice = obj_path_list.length == 1 ? gettext('{user} moved folder {folderName} in library {libraryName}.') : gettext('{user} moved folder {folderName} and {folderCount} other folder(s) in library {libraryName}.');
            break;
          // no default
        }
        notice = notice.replace('{folderName}', folderLink);
        notice = notice.replace('{folderCount}', obj_path_list.length - 1);
      }

      notice = notice.replace('{user}', userLink);
      notice = notice.replace('{libraryName}', repoLink);

      return { avatar_url, notice };
    }

    if (noticeType === MSG_TYPE_DELETED_FILES) {
      const repoURL = `${siteRoot}library/${repo_id}/${encodeURIComponent(repo_name)}/`;
      const repoLink = `<a href=${repoURL} target="_blank">${Utils.HTMLescape(repo_name)}</a>`;
      let notice = gettext('Your library {libraryName} has recently deleted a large number of files.');
      notice = notice.replace('{libraryName}', repoLink);
      return { avatar_url: `${mediaUrl}/avatars/default.png`, notice };
    }

    if (noticeType === MSG_TYPE_FACE_CLUSTER) {
      const repoURL = `${siteRoot}library/${repo_id}/${encodeURIComponent(repo_name)}/`;
      const repoLink = `<a href=${repoURL} target="_blank">${Utils.HTMLescape(repo_name)}</a>`;
      let notice = gettext('Face recognition is done for library {libraryName}.');
      notice = notice.replace('{libraryName}', repoLink);
      return { avatar_url: `${mediaUrl}/avatars/default.png`, notice };
    }

    if (noticeType === MSG_TYPE_SAML_SSO_FAILED) {
      const { error_msg } = detail;
      let notice = gettext(error_msg);
      return { avatar_url: `${mediaUrl}/avatars/default.png`, notice };
    }

    if (noticeType === MSG_TYPE_SEADOC_COMMENT) {
      let avatar_url = detail.avatar_url;
      let notice = detail.comment;
      let username = detail.user_name;
      let is_resolved = detail.is_resolved;
      let sdoc_name = detail.sdoc_name;
      const sdoc_path = detail.sdoc_path;
      const sdoc_href = siteRoot + 'lib/' + repo_id + '/file' + encodeURIComponent(sdoc_path);
      let sdoc_link = '<a href=' + sdoc_href + '>' + Utils.HTMLescape(sdoc_name) + '</a>';
      processor.process(notice, (error, vfile) => {
        notice = String(vfile);
      });
      if (is_resolved) {
        if (detail.resolve_comment && detail.resolve_comment !== '\u200B') {
          notice = gettext('Marked "{resolve_comment}" as resolved in document {sdoc_link}');
          notice = notice.replace('{resolve_comment}', detail.resolve_comment);
          notice = notice.replace('{sdoc_link}', sdoc_link);
        } else {
          notice = gettext('Marked as resolved in document {sdoc_link}');
          notice = notice.replace('{sdoc_link}', sdoc_link);
        }
      } else {
        notice = gettext('Added a new comment in document {sdoc_link}:').replace('{sdoc_link}', sdoc_link) + notice;
      }
      return { avatar_url, username, notice };
    }

    if (noticeType === MSG_TYPE_SEADOC_REPLY) {
      let avatar_url = detail.avatar_url;
      let notice = detail.reply;
      let username = detail.user_name;
      let is_resolved = detail.is_resolved;
      let sdoc_name = detail.sdoc_name;
      const sdoc_path = detail.sdoc_path;
      const sdoc_href = siteRoot + 'lib/' + repo_id + '/file' + encodeURIComponent(sdoc_path);
      let sdoc_link = '<a href=' + sdoc_href + '>' + Utils.HTMLescape(sdoc_name) + '</a>';
      processor.process(notice, (error, vfile) => {
        notice = String(vfile);
      });
      if (is_resolved) {
        if (detail.resolve_comment && detail.resolve_comment !== '\u200B') {
          notice = gettext('Marked "{resolve_comment}" as resolved in document {sdoc_link}');
          notice = notice.replace('{resolve_comment}', detail.resolve_comment);
          notice = notice.replace('{sdoc_link}', sdoc_link);
        } else {
          notice = gettext('Marked as resolved in document {sdoc_link}');
          notice = notice.replace('{sdoc_link}', sdoc_link);
        }
      } else {
        notice = gettext('Added a new reply in document {sdoc_link}:').replace('{sdoc_link}', sdoc_link) + notice;
      }
      return { avatar_url, username, notice };
    }
    if (noticeType === MSG_TYPE_REPO_ARCHIVED) {
      const repoURL = `${siteRoot}library/${repo_id}/${encodeURIComponent(repo_name)}/`;
      const repoLink = `<a href=${repoURL} target="_blank">${Utils.HTMLescape(repo_name)}</a>`;
      let notice = gettext('Library {libraryName} has been archived.');
      notice = notice.replace('{libraryName}', repoLink);
      return { avatar_url: `${mediaUrl}/avatars/default.png`, notice };
    }

    if (noticeType === MSG_TYPE_REPO_UNARCHIVED) {
      const repoURL = `${siteRoot}library/${repo_id}/${encodeURIComponent(repo_name)}/`;
      const repoLink = `<a href=${repoURL} target="_blank">${Utils.HTMLescape(repo_name)}</a>`;
      let notice = gettext('Library {libraryName} has been unarchived.');
      notice = notice.replace('{libraryName}', repoLink);
      return { avatar_url: `${mediaUrl}/avatars/default.png`, notice };
    }

    if (noticeType === MSG_TYPE_REPO_ARCHIVE_FAILED) {
      const repoURL = `${siteRoot}library/${repo_id}/${encodeURIComponent(repo_name)}/`;
      const repoLink = `<a href=${repoURL} target="_blank">${Utils.HTMLescape(repo_name)}</a>`;
      let notice = gettext('Library {libraryName} archive failed.');
      notice = notice.replace('{libraryName}', repoLink);
      return { avatar_url: `${mediaUrl}/avatars/default.png`, notice };
    }

    if (noticeType === MSG_TYPE_REPO_UNARCHIVE_FAILED) {
      const repoURL = `${siteRoot}library/${repo_id}/${encodeURIComponent(repo_name)}/`;
      const repoLink = `<a href=${repoURL} target="_blank">${Utils.HTMLescape(repo_name)}</a>`;
      let notice = gettext('Library {libraryName} unarchive failed.');
      notice = notice.replace('{libraryName}', repoLink);
      return { avatar_url: `${mediaUrl}/avatars/default.png`, notice };
    }

    if (noticeType === MSG_TYPE_BLOXBERG) {
      const avatar_url = `${mediaUrl}/avatars/default.png`;
      let parsedDetail = detail;
      if (typeof detail === 'string') {
        try {
          parsedDetail = JSON.parse(detail);
        } catch (e) {
          parsedDetail = { message: detail };
        }
      }
      const status = parsedDetail.status;
      const certUrl = parsedDetail.cert_url;
      const safeRepoName = Utils.HTMLescape(parsedDetail.repo_name || '');
      const safeFileName = Utils.HTMLescape(parsedDetail.file_name || '');
      if (status === 'done') {
        const targetLabel = parsedDetail.content_type === 'dir'
          ? gettext('library {name}').replace('{name}', safeRepoName)
          : gettext('file {name}').replace('{name}', safeFileName);
        if (enableBloxberg && certUrl) {
          const linkText = parsedDetail.content_type === 'dir'
            ? gettext('View certified snapshot')
            : gettext('View & verify certificate');
          const safeCertUrl = Utils.HTMLescape(certUrl);
          const notice = `${gettext('Blockchain certification completed for')} ${targetLabel}. <a href="${safeCertUrl}" target="_blank" rel="noopener noreferrer">${linkText}</a>`;
          return { avatar_url, notice };
        }
        return {
          avatar_url,
          notice: `${gettext('Blockchain certification completed for')} ${targetLabel}.`,
        };
      }
      return {
        avatar_url,
        notice: Utils.HTMLescape(parsedDetail.message || gettext('Blockchain certification update.')),
      };
    }

    return { avatar_url: null, notice: null, username: null };
  }

  onNoticeItemClick = () => {
    let item = this.props.noticeItem;
    if (item.seen === true) {
      return;
    }
    this.props.onNoticeItemClick(item);
  };

  render() {
    let noticeItem = this.props.noticeItem;
    let { avatar_url, username, notice } = this.generateNoticeInfo();
    if (!avatar_url && !notice) {
      return '';
    }
    const displayName = username || gettext('System');

    return this.props.tr ? (
      <tr className='notification-item'>
        <td className="text-center">
          {!noticeItem.seen &&
            <span
              className="notification-point"
              onClick={this.onMarkNotificationRead}
              tabIndex={0}
              role="button"
              aria-label={gettext('Mark notification as read')}
              onKeyDown={Utils.onKeyDown}
            >
            </span>
          }
        </td>
        <td className="text-truncate">
          <img src={avatar_url} width="32" height="32" className="avatar" alt="" />
          <span className="ml-2 notification-user-name" title={displayName}>{displayName}</span>
        </td>
        <td className="pr-1 pr-md-8">
          <p className="m-0" dangerouslySetInnerHTML={{ __html: notice }}></p>
        </td>
        <td>
          {dayjs(noticeItem.time).locale(lang).fromNow()}
        </td>
      </tr>
    ) : (
      <li
        className='notification-item'
        onClick={this.onNoticeItemClick}
        tabIndex={0}
        role="button"
        aria-label={gettext('View notification')}
        onKeyDown={Utils.onKeyDown}
      >
        <div className="notification-item-header">
          {!noticeItem.seen &&
            <span className="notification-point" onClick={this.onMarkNotificationRead}></span>
          }
          <div className="notification-header-info">
            <div className="notification-user-detail">
              <img className="notification-user-avatar" src={avatar_url} alt="" />
              <span className="ml-2 notification-user-name" title={displayName}>{displayName}</span>
            </div>
            <span className="notification-time">{dayjs(noticeItem.time).locale(lang).fromNow()}</span>
          </div>
        </div>
        <div className="notification-content-wrapper">
          <div dangerouslySetInnerHTML={{ __html: notice }}></div>
        </div>
      </li>
    );
  }
}

NoticeItem.propTypes = propTypes;

export default NoticeItem;
