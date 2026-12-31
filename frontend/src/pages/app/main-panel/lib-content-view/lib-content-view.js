import React from 'react';
import { DndProvider } from 'react-dnd';
import { HTML5Backend } from 'react-dnd-html5-backend';
import MediaQuery from 'react-responsive';
import { Modal } from 'reactstrap';
import { navigate } from '@gatsbyjs/reach-router';
import classnames from 'classnames';
import Cookies from 'js-cookie';
import PropTypes from 'prop-types';
import metadataAPI from '@/api/metadata-api';
import { seafileAPI } from '@/api/seafile-api';
import CopyMoveDirentProgressDialog from '@/components/dialog/copy-move-dirent-progress-dialog';
import DeleteFolderDialog from '@/components/dialog/delete-folder-dialog';
import LibDecryptDialog from '@/components/dialog/lib-decrypt-dialog';
import FileUploader from '@/components/file-uploader/file-uploader';
import ModalPortal from '@/components/modal-portal';
import toaster from '@/components/toast';
import treeHelper from '@/components/tree-view/tree-helper';
import TreeNode from '@/components/tree-view/tree-node';
import { PRIVATE_FILE_TYPE, DIRENT_DETAIL_SHOW_KEY, TREE_PANEL_STATE_KEY, RECENTLY_USED_LIST_KEY } from '@/constants';
import {
  LIST_VIEW_HIDDEN_COLUMNS_DEFAULT,
  getDirHiddenColumnKeys,
  DIR_BASE_COLUMNS,
  DIR_TABLE_NOT_DISPLAY_COLUMN_KEYS,
  getDirTableHiddenColumnKeys,
  DIR_TABLE_DEFAULT_METADATA_COLUMNS,
  getDirTableRowHeightKey
} from '@/constants/dir-column-config';
import { EVENT_BUS_TYPE } from '@/constants/event-bus-type';
import {
  LIST_MODE,
  TABLE_MODE,
  GRID_MODE,
  METADATA_MODE,
  TAGS_MODE,
  HISTORY_MODE,
  SETTINGS_MODE,
  TRASH_MODE,
  CHAT_MODE
} from '@/constants/view-mode';
import CurDirPath from '@/features/library-view/cur-dir-path';
import DirTool from '@/features/library-view/cur-dir-path/dir-tool';
import DirColumnView from '@/features/library-view/dir-column-view';
import { getDirTableColumnOrder, setDirTableColumnOrder } from '@/features/library-view/dir-table-view/columns';
import Detail from '@/features/library-view/dirent-detail';
import SelectedDirentsToolbar from '@/features/library-view/toolbar/selected-dirents-toolbar';
import ViewToolbar from '@/features/library-view/toolbar/view-toolbar';
import { ROW_HEIGHT } from '@/features/metadata/constants';
import { PRIVATE_COLUMN_KEY } from '@/features/metadata/constants/column/private';
import { MetadataProvider } from '@/features/metadata/hooks/metadata';
import { MetadataMiddlewareProvider } from '@/features/metadata/hooks/metadata-middleware';
import Column from '@/features/metadata/model/column';
import { normalizeColumns } from '@/features/metadata/utils/column';
import { FileOperationsProvider, MetadataStatusProvider } from '@/hooks';
import { Dirent, FileTag, RepoTag, RepoInfo } from '@/models';
import RepoNotificationWebSocket from '@/services/repo-notification-websocket';
import {
  chatAndSearchAvailable,
  enableThumbnailServer,
  gettext,
  SF_DIRECTORY_TREE_SORT_BY_KEY,
  SF_DIRECTORY_TREE_SORT_ORDER_KEY,
  siteRoot,
  thumbnailSizeForOriginal,
  username
} from '@/utils/constants';
import dayjs from '@/utils/dayjs';
import EventBus, { eventBus } from '@/utils/event-bus';
import { Utils } from '@/utils/utils';

import '@/css/lib-content-view.css';

const propTypes = {
  eventBus: PropTypes.object,
  isSidePanelFolded: PropTypes.bool,
  pathPrefix: PropTypes.array.isRequired,
  onTabNavClick: PropTypes.func.isRequired,
  repoID: PropTypes.string,
};

const DIR_SORT_BY_KEY = 'seafile-repo-dir-sort-by';
const DIR_SORT_ORDER_KEY = 'seafile-repo-dir-sort-order';

class LibContentView extends React.Component {

  constructor(props) {
    super(props);
    let isTreePanelShown = true;
    const storedTreePanelState = localStorage.getItem(TREE_PANEL_STATE_KEY);
    if (storedTreePanelState != undefined) {
      isTreePanelShown = storedTreePanelState === 'true';
    }

    this.socket = new RepoNotificationWebSocket(this.onMessageCallback, this.props.repoID);
    this.state = {
      currentMode: Cookies.get('seafile_view_mode') || LIST_MODE,
      isTreePanelShown: isTreePanelShown, // display the 'dirent tree' side panel
      path: '',
      pathExist: true,
      isViewFile: false,
      currentRepoInfo: null,
      repoName: '',
      repoEncrypted: false,
      libNeedDecrypt: false,
      isGroupOwnedRepo: false,
      userPerm: '',
      selectedDirentList: [],
      lastSelectedIndex: null,
      fileTags: [],
      repoTags: [],
      usedRepoTags: [],
      isTreeDataLoading: true,
      treeData: treeHelper.buildTree(),
      currentNode: null,
      isFileLoading: true,
      filePermission: '',
      content: '',
      lastModified: '',
      latestContributor: '',
      isDirentListLoading: true,
      direntList: [],
      isDirentSelected: false,
      sortBy: localStorage.getItem(DIR_SORT_BY_KEY) || 'name',
      sortOrder: localStorage.getItem(DIR_SORT_ORDER_KEY) || 'asc',
      isAllDirentSelected: false,
      dirID: '', // for update dir list
      errorMsg: '',
      isDirentDetailShow: false, // initialize as false, will be updated based on mode
      itemsShowLength: 100,
      isSessionExpired: false,
      isCopyMoveProgressDialogShow: false,
      isDeleteFolderDialogOpen: false,
      asyncCopyMoveTaskId: '',
      asyncOperationType: 'move',
      asyncOperationProgress: 0,
      asyncOperatedFilesLength: 0,
      viewId: '0000',
      tagId: '',
      currentDirent: null,
      detailDirent: null,
      columns: DIR_BASE_COLUMNS,
      tableViewColumns: DIR_BASE_COLUMNS,
      tableViewColumnOrder: this.props.repoID ? getDirTableColumnOrder(this.props.repoID) : null,
      hiddenColumnKeys: this.props.repoID ? JSON.parse(localStorage.getItem(getDirHiddenColumnKeys(this.props.repoID))) || LIST_VIEW_HIDDEN_COLUMNS_DEFAULT : LIST_VIEW_HIDDEN_COLUMNS_DEFAULT,
      hiddenTableViewColumnKeys: this.props.repoID ? JSON.parse(localStorage.getItem(getDirTableHiddenColumnKeys(this.props.repoID))) || DIR_TABLE_NOT_DISPLAY_COLUMN_KEYS : DIR_TABLE_NOT_DISPLAY_COLUMN_KEYS,
      enableMetadata: false,
      enableAISummary: false,
      metadata: null,
      isCrossRepoMove: false,
      rowHeight: Number(localStorage.getItem(getDirTableRowHeightKey(this.props.repoID))) || ROW_HEIGHT
    };
    this.oldOnpopstate = window.onpopstate;
    window.app.pageOptions.enableAISummary = false;
    window.onpopstate = this.onpopstate;
    this.lastModifyTime = new Date();
    this.isNeedUpdateHistoryState = true; // Load, refresh page, switch mode for the first time, no need to set historyState
    this.unsubscribeEventBus = null;
    this.cachedColumns = null;
    this.cachedTableViewColumns = null;
    this.copyMoveProgressTimer = null;
    this.isCopyMoveProgressPolling = false;
    this.pendingRepoUpdate = null;
    this.dirColumnViewRef = React.createRef();
    this.direntListRequest = null;
  }

  updateCurrentDirent = (dirent = null) => {
    this.setState({ currentDirent: dirent });
  };

  updateDetailDirent = (dirent = null) => {
    this.setState({ detailDirent: dirent });
  };

  updateCurrentNotExistDirent = (deletedDirent) => {
    const { currentDirent, detailDirent } = this.state;
    const nextState = {};
    if (currentDirent && deletedDirent.name === currentDirent.name) {
      nextState.currentDirent = null;
    }
    if (detailDirent && deletedDirent.name === detailDirent.name) {
      nextState.detailDirent = null;
    }
    if (Object.keys(nextState).length > 0) {
      this.setState(nextState);
    }
  };

  showDirentDetail = (params) => {
    const { dirent } = params || {};
    const newState = {
      isDirentDetailShow: true
    };
    if (dirent) {
      newState.detailDirent = dirent;
    }
    this.setState(newState, () => {
      localStorage.setItem(DIRENT_DETAIL_SHOW_KEY, true);
    });
  };

  toggleDirentDetail = () => {
    const newState = !this.state.isDirentDetailShow;
    this.setState({ isDirentDetailShow: newState }, () => {
      localStorage.setItem(DIRENT_DETAIL_SHOW_KEY, newState);
    });
  };

  closeDirentDetail = () => {
    this.setState({ isDirentDetailShow: false }, () => {
      localStorage.setItem(DIRENT_DETAIL_SHOW_KEY, false);
    });
  };

  canUseAIChat = (repoInfo = this.state.currentRepoInfo) => {
    return Boolean(chatAndSearchAvailable && this.state.enableAISummary && repoInfo && !repoInfo.is_virtual);
  };

  componentDidMount() {
    this.unsubscribeEvent = this.props.eventBus.subscribe(EVENT_BUS_TYPE.SEARCH_LIBRARY_CONTENT, this.onSearchedClick);
    this.unsubscribeSelectSearchedTag = this.props.eventBus.subscribe(EVENT_BUS_TYPE.SELECT_TAG, this.onTreeNodeClick);

    this.unsubscribeSwitchToHistoryView = eventBus.subscribe(EVENT_BUS_TYPE.SWITCH_TO_HISTORY_VIEW, this.switchToHistoryView);
    this.unsubscribeSwitchToChatView = eventBus.subscribe(EVENT_BUS_TYPE.SWITCH_TO_CHAT_VIEW, this.switchToChatView);
    this.unsubscribeSwitchToSettingsView = eventBus.subscribe(EVENT_BUS_TYPE.SWITCH_TO_SETTINGS_VIEW, this.switchToSettingsView);
    this.unsubscribeSwitchToTagsView = eventBus.subscribe(EVENT_BUS_TYPE.SWITCH_TO_TAGS_VIEW, this.switchToTagsView);
    this.unsubscribeSwitchToTrashView = eventBus.subscribe(EVENT_BUS_TYPE.SWITCH_TO_TRASH_VIEW, this.switchToTrashView);
    this.unsubscribeUpdateTrashPath = eventBus.subscribe(EVENT_BUS_TYPE.UPDATE_TRASH_PATH, this.updateTrashPath);

    this.unsubscribeColumnVisibilityChanged = this.props.eventBus.subscribe(EVENT_BUS_TYPE.HIDDEN_COLUMNS_CHANGED, this.onHiddenColumnKeys);
    this.unsubscribeTableViewColumnVisibilityChanged = this.props.eventBus.subscribe(EVENT_BUS_TYPE.HIDDEN_TABLE_VIEW_COLUMNS_CHANGED, this.onHiddenTableViewColumnKeys);
    this.unsubscribeModifyRowHeight = this.props.eventBus.subscribe(EVENT_BUS_TYPE.MODIFY_ROW_HEIGHT, this.onModifyRowHeight);

    this.unsubscribeDirentMetadataChanged = eventBus.subscribe(EVENT_BUS_TYPE.DIRENT_METADATA_CHANGED, this.updateDirentMetadata);
    this.unsubscribeColumnDataModified = eventBus.subscribe(EVENT_BUS_TYPE.COLUMN_DATA_MODIFIED, this.onColumnDataModified);

    this.calculatePara(this.props);
  }

  onMessageCallback = (noticeData) => {
    /**
     * noticeData structure:
     * {
     *  type: 'file-lock-changed', // operation type
     *  content: {}
     * }
     */
    if (noticeData.type === 'file-lock-changed') {
      const getFilePath = (noticeData) => {
        if (!noticeData.content || !noticeData.content.path) {
          return '';
        }
        const path = noticeData.content.path.replace(/^\/+/, '');
        const lastSlashIndex = path.lastIndexOf('/');
        return lastSlashIndex === -1 ? '' : path.slice(0, lastSlashIndex);
      };

      let currentPath = this.state.path;
      currentPath = currentPath.slice(1); // remove the leading '/'
      const noticeFilePath = getFilePath(noticeData);

      if (currentPath === noticeFilePath) {
        // update file status
        const fileNameObj = { name: noticeData.content.path.split('/').pop() };
        if (noticeData.content.change_event === 'locked') {
          const updates = {
            is_freezed: noticeData.content.expire === -1,
            is_locked: true,
            locked_by_me: true,
            lock_owner_name: noticeData.content.lock_user.split('@')[0]
          };
          this.updateDirent(fileNameObj, updates);
        } else if (noticeData.content.change_event === 'unlocked') {
          const updates = {
            is_locked: false,
            locked_by_me: false,
            lock_owner_name: ''
          };
          this.updateDirent(fileNameObj, updates);
        }
      }
    } else if (noticeData.type === 'repo-update') {
      const { repoID } = this.props;
      const { path } = this.state;
      if (path.includes(PRIVATE_FILE_TYPE.FILE_EXTENDED_PROPERTIES)) return;
      if (this.state.isCopyMoveProgressDialogShow && this.state.asyncOperationType === 'move') {
        this.pendingRepoUpdate = { repoID, path };
        return;
      }
      this.refreshDirFromRepoUpdate(repoID, path);
    }
  };

  refreshDirFromRepoUpdate = (repoID, path) => {
    const request = this.direntListRequest;

    seafileAPI.listDir(repoID, path, { with_thumbnail: true }).then(res => {
      if (this.direntListRequest !== request || this.props.repoID !== repoID || this.state.path !== path) return;
      if (this.state.isCopyMoveProgressDialogShow && this.state.asyncOperationType === 'move') {
        this.pendingRepoUpdate = { repoID, path };
        return;
      }

      const { dirent_list, user_perm: userPerm, dir_id: dirID, metadata } = res.data;

      const columns = this.enrichColumns(metadata);
      const tableViewColumns = this.getTableViewColumns(metadata);
      const enrichedDirentList = this.enrichDirentListWithMetadata(dirent_list, metadata);
      const direntList = Utils.sortDirents(enrichedDirentList, this.state.sortBy, this.state.sortOrder);

      this.setState({
        pathExist: true,
        userPerm,
        isDirentListLoading: false,
        direntList,
        dirID,
        isSessionExpired: false,
        currentDirent: null,
        detailDirent: null,
        columns,
        tableViewColumns,
        metadata,
      });

      // Synchronize tree panel with updated directory list
      if (this.state.isTreePanelShown && this.isTreeReady(path)) {
        const tree = this.state.treeData.clone();
        const currentNode = tree.getNodeByPath(path);

        if (currentNode && currentNode.isLoaded) {
          this.addResponseListToNode(dirent_list, currentNode);
          this.setState({ treeData: tree });
        }
      }
    });
  };

  flushPendingRepoUpdate = () => {
    const pending = this.pendingRepoUpdate;
    this.pendingRepoUpdate = null;
    if (!pending) return;
    if (this.props.repoID !== pending.repoID || this.state.path !== pending.path) return;
    this.refreshDirFromRepoUpdate(pending.repoID, pending.path);
  };

  calculatePara = async (props) => {
    const { repoID } = props;

    const { path, viewId, tagId, isHistory, isSettings, isTrash, isChat } = this.getInfoFromLocation(repoID);
    let currentMode;
    if (isSettings) {
      currentMode = SETTINGS_MODE;
    } else if (isTrash) {
      currentMode = TRASH_MODE;
    } else if (isHistory) {
      currentMode = HISTORY_MODE;
    } else if (isChat && chatAndSearchAvailable) {
      currentMode = CHAT_MODE;
    } else if (tagId) {
      currentMode = TAGS_MODE;
    } else if (viewId) {
      currentMode = METADATA_MODE;
    } else {
      currentMode = Cookies.get('seafile_view_mode') || LIST_MODE;
    }
    // Initialize isDirentDetailShow from localStorage, but only for modes that use it
    const storedDirentDetailShowState = localStorage.getItem(DIRENT_DETAIL_SHOW_KEY);

    try {
      const repoInfo = await this.fetchRepoInfo(repoID);
      const canUseAIChat = this.canUseAIChat(repoInfo);
      if (currentMode === CHAT_MODE && !canUseAIChat) {
        currentMode = Cookies.get('seafile_view_mode') || LIST_MODE;
      }
      const isDirentDetailShow = !isSettings && !isHistory && !isTrash && currentMode !== CHAT_MODE && storedDirentDetailShowState === 'true';
      const isGroupOwnedRepo = repoInfo.owner_email.includes('@seafile_group');
      document.title = repoInfo.repo_name;

      this.setState({
        treeData: treeHelper.buildTree(),
        currentRepoInfo: repoInfo,
        repoName: repoInfo.repo_name,
        libNeedDecrypt: repoInfo.lib_need_decrypt,
        repoEncrypted: repoInfo.encrypted,
        isGroupOwnedRepo,
        path,
        viewId,
        tagId,
        currentMode,
        isDirentDetailShow,
      }, () => {
        if (this.state.isTreePanelShown) {
          this.loadSidePanel(path);
        }
      });

      if (repoInfo.permission.startsWith('custom-')) {
        await this.setCustomPermission(repoID, repoInfo.permission);
      }

      this.isNeedUpdateHistoryState = false;

      if (!repoInfo.lib_need_decrypt && currentMode !== CHAT_MODE) {
        this.loadDirData(path);
      }
    } catch (error) {
      this.handleError(error);
    }
  };

  getInfoFromLocation = (repoID) => {
    const urlParams = new URLSearchParams(window.location.search);
    const viewId = urlParams.get('view');
    if (viewId) return { path: `/${PRIVATE_FILE_TYPE.FILE_EXTENDED_PROPERTIES}/${viewId}`, viewId };

    const tagId = urlParams.get('tag');
    if (tagId) return { path: `/${PRIVATE_FILE_TYPE.TAGS_PROPERTIES}/${tagId}`, tagId };

    const isSettings = urlParams.get('settings');
    if (isSettings) return { path: '/', isSettings: true };

    const isHistory = urlParams.get('history');
    if (isHistory) return { path: '/', isHistory: true };

    const isChat = urlParams.get('chat');
    if (isChat) return { path: '/', isChat: true };

    let location = window.location.href.split('?')[0];
    location = decodeURIComponent(location);
    let path = location.slice(location.indexOf(repoID) + repoID.length + 1);
    path = path.slice(path.indexOf('/'));
    if (path.length > 1 && path.endsWith('/')) {
      path = path.slice(0, -1);
    }

    const isTrash = urlParams.get('trash');
    if (isTrash) return { path: path, isTrash: true };

    return { path };
  };

  fetchRepoInfo = async (repoID) => {
    const repoRes = await seafileAPI.getRepoInfo(repoID);
    return new RepoInfo(repoRes.data);
  };

  setCustomPermission = async (repoID, permission) => {
    const permissionID = permission.split('-')[1];
    const permissionRes = await seafileAPI.getCustomPermission(repoID, permissionID);
    window.custom_permission = permissionRes.data.permission;
  };

  handleError = (error) => {
    let errorMsg = gettext('Please check the network.');
    if (error.response) {
      errorMsg = error.response.data.error_msg || gettext('Error');
    }
    this.setState({
      isDirentListLoading: false,
      errorMsg: errorMsg
    });
    toaster.danger(errorMsg);
  };

  componentWillUnmount() {
    this.stopAsyncCopyMoveProgress();
    this.onAsyncMoveComplete = null;
    this.crossRepoMoveInfo = null;
    this.pendingRepoUpdate = null;
    window.onpopstate = this.oldOnpopstate;
    this.direntListRequest = null;
    this.unsubscribeEvent();
    this.unsubscribeEventBus && this.unsubscribeEventBus();
    this.unsubscribeSelectSearchedTag && this.unsubscribeSelectSearchedTag();
    this.unsubscribeSwitchToHistoryView && this.unsubscribeSwitchToHistoryView();
    this.unsubscribeSwitchToChatView && this.unsubscribeSwitchToChatView();
    this.unsubscribeSwitchToSettingsView && this.unsubscribeSwitchToSettingsView();
    this.unsubscribeSwitchToTagsView && this.unsubscribeSwitchToTagsView();
    this.unsubscribeColumnVisibilityChanged && this.unsubscribeColumnVisibilityChanged();
    this.unsubscribeTableViewColumnVisibilityChanged && this.unsubscribeTableViewColumnVisibilityChanged();
    this.unsubscribeDirentStatusChanged && this.unsubscribeDirentStatusChanged();
    this.unsubscribeColumnDataModified && this.unsubscribeColumnDataModified();
    this.unsubscribeModifyRowHeight && this.unsubscribeModifyRowHeight();
    this.props.eventBus.dispatch(EVENT_BUS_TYPE.CURRENT_LIBRARY_CHANGED, {
      repoID: '',
      repoName: '',
      path: '',
      isViewFile: false,
      isLibView: false,
      currentRepoInfo: null,
    });
    this.socket.close();
    this.props.resetTitle();
  }

  componentDidUpdate(prevProps, prevState) {
    if (prevProps.repoID !== this.props.repoID) {
      const repoID = this.props.repoID;
      const hiddenColumnKeys = repoID ? JSON.parse(localStorage.getItem(getDirHiddenColumnKeys(repoID))) || LIST_VIEW_HIDDEN_COLUMNS_DEFAULT : LIST_VIEW_HIDDEN_COLUMNS_DEFAULT;
      const hiddenTableViewColumnKeys = repoID ? JSON.parse(localStorage.getItem(getDirTableHiddenColumnKeys(repoID))) || DIR_TABLE_NOT_DISPLAY_COLUMN_KEYS : DIR_TABLE_NOT_DISPLAY_COLUMN_KEYS;
      const tableViewColumnOrder = repoID ? getDirTableColumnOrder(repoID) : null;
      this.setState({ hiddenColumnKeys, hiddenTableViewColumnKeys, tableViewColumnOrder });
      this.calculatePara(this.props);
    }

    this.lastModifyTime = new Date();
    this.props.eventBus.dispatch(EVENT_BUS_TYPE.CURRENT_LIBRARY_CHANGED, {
      repoID: this.props.repoID,
      repoName: this.state.repoName,
      currentRepoInfo: this.state.currentRepoInfo,
      path: this.state.path,
      isViewFile: this.state.isViewFile,
      isLibView: true,
    });
  }

  onpopstate = (event) => {
    const { repoID } = this.props;
    if (!window.location.pathname.startsWith(`${siteRoot}library/${repoID}/`)) return;

    this.direntListRequest = null;
    const { path: urlPath, viewId, tagId, isSettings, isTrash, isChat } = this.getInfoFromLocation(repoID);

    let currentMode;
    let resolvedPath = urlPath;
    let resolvedTagId = tagId;

    if (isSettings) {
      currentMode = SETTINGS_MODE;
    } else if (isTrash) {
      currentMode = TRASH_MODE;
    } else if (isChat && this.canUseAIChat()) {
      currentMode = CHAT_MODE;
    } else if (tagId) {
      currentMode = TAGS_MODE;
    } else if (viewId) {
      currentMode = METADATA_MODE;
    } else {
      currentMode = Cookies.get('seafile_view_mode') || LIST_MODE;
    }

    this.setState({
      path: resolvedPath,
      viewId: currentMode === LIST_MODE ? '' : viewId,
      tagId: currentMode === LIST_MODE ? '' : resolvedTagId,
      currentMode,
      isViewFile: false,
    });

    if ([LIST_MODE, GRID_MODE, TABLE_MODE].includes(currentMode)) {
      this.loadDirentList(resolvedPath, event.state?.directoryScroll);
    }
  };

  onRepoUpdateEvent = () => {
    let currentTime = new Date();
    if ((parseFloat(currentTime - this.lastModifyTime) / 1000) <= 5) {
      return;
    }
    let repoID = this.props.repoID;
    let { path, dirID } = this.state;

    if (this.state.isTreePanelShown) {
      if (this.state.isViewFile) {
        this.updateColumnMarkdownData(path);
      } else {
        seafileAPI.dirMetaData(repoID, path).then((res) => {
          if (res.data.id !== dirID) {
            this.loadDirentList(path);
          }
        }).catch(error => {
          let errMessage = Utils.getErrorMsg(error);
          toaster.danger(errMessage);
        });
      }
    } else {
      seafileAPI.dirMetaData(repoID, path).then((res) => {
        if (res.data.id !== dirID) {
          this.loadDirentList(path);
        }
      }).catch(error => {
        let errMessage = Utils.getErrorMsg(error);
        toaster.danger(errMessage);
      });
    }
  };

  updateUsedRepoTags = () => {
    let repoID = this.props.repoID;
    seafileAPI.listRepoTags(repoID).then(res => {
      let repoTags = [];
      let usedRepoTags = [];
      res.data.repo_tags.forEach(item => {
        const repoTag = new RepoTag(item);
        repoTags.push(repoTag);
        if (repoTag.fileCount > 0) {
          usedRepoTags.push(repoTag);
        }
      });
      this.setState({
        repoTags: repoTags,
        usedRepoTags: usedRepoTags
      });
    }).catch(error => {
      let errMessage = Utils.getErrorMsg(error);
      toaster.danger(errMessage);
    });
  };

  updateColumnMarkdownData = (filePath) => {
    let repoID = this.props.repoID;
    // update state
    this.setState({
      path: filePath,
      isViewFile: true
    });

    // update data
    seafileAPI.getFileInfo(repoID, filePath).then((res) => {
      let { mtime, permission, last_modifier_name } = res.data;
      seafileAPI.getFileDownloadLink(repoID, filePath).then((res) => {
        seafileAPI.getFileContent(res.data).then((res) => {
          if (this.state.content !== res.data) {
            this.setState({ isFileLoading: true });
          }
          this.setState({
            content: res.data,
            filePermission: permission,
            latestContributor: last_modifier_name,
            lastModified: dayjs.unix(mtime).fromNow(),
            isFileLoading: false,
          });
        });
      });
    }).catch(() => {
      this.setState({
        isFileLoading: false,
      });
    });
  };

  // load data
  loadDirData = (path) => {
    this.updateUsedRepoTags();
    if (!(path.includes(PRIVATE_FILE_TYPE.FILE_EXTENDED_PROPERTIES) || path.includes(PRIVATE_FILE_TYPE.TAGS_PROPERTIES))) {
      this.showDir(path);
    }
  };

  loadSidePanel = (path) => {
    let repoID = this.props.repoID;
    if (path === '/' || path.includes(PRIVATE_FILE_TYPE.FILE_EXTENDED_PROPERTIES) || path.includes(PRIVATE_FILE_TYPE.TAGS_PROPERTIES)) {
      seafileAPI.listDir(repoID, '/').then(res => {
        const { dirent_list, user_perm } = res.data;
        let tree = this.state.treeData;
        this.addResponseListToNode(dirent_list, tree.root);
        this.setState({
          isTreeDataLoading: false,
          treeData: tree,
          userPerm: user_perm,
        });
      }).catch(() => {
        this.setState({ isTreeDataLoading: false });
      });
    } else {
      this.loadNodeAndParentsByPath(path);
    }
  };

  showDir = (path) => {
    let repoID = this.props.repoID;

    if (this.isNeedUpdateHistoryState) {
      const scrollElement = this.dirColumnViewRef.current?.getDirectoryScrollElement();
      if (scrollElement) {
        window.history.replaceState({
          ...window.history.state,
          directoryScroll: { mode: this.state.currentMode, top: scrollElement.scrollTop },
        }, '');
      }
    }

    if (!this.state.isSessionExpired) {
      // update state
      this.setState({
        isDirentListLoading: true,
        isViewFile: false,
        selectedDirentList: [],
        currentDirent: null,
        detailDirent: null,
      });
    }

    // update data
    this.loadDirentList(path);

    if (!this.isNeedUpdateHistoryState) {
      this.isNeedUpdateHistoryState = true;
      return;
    }
    // update location
    let repoInfo = this.state.currentRepoInfo;
    let url = siteRoot + 'library/' + repoID + '/' + encodeURIComponent(repoInfo.repo_name) + Utils.encodePath(path);
    window.history.pushState({ url: url, path: path }, path, url);
  };

  showFile = (filePath, noRedirection) => {
    let repoID = this.props.repoID;

    if (this.state.isTreePanelShown) {
      seafileAPI.listFileTags(repoID, filePath).then(res => {
        let fileTags = res.data.file_tags.map(item => {
          return new FileTag(item);
        });
        this.setState({ fileTags: fileTags });
      }).catch(error => {
        let errMessage = Utils.getErrorMsg(error);
        toaster.danger(errMessage);
      });
    }

    // update state
    this.setState({
      isFileLoading: true,
      path: noRedirection ? this.state.path : filePath,
      isViewFile: true
    });

    // update data
    seafileAPI.getFileInfo(repoID, filePath).then((res) => {
      let { mtime, permission, last_modifier_name } = res.data;
      seafileAPI.getFileDownloadLink(repoID, filePath).then((res) => {
        seafileAPI.getFileContent(res.data).then((res) => {
          this.setState({
            content: res.data,
            filePermission: permission,
            latestContributor: last_modifier_name,
            lastModified: dayjs.unix(mtime).fromNow(),
            isFileLoading: false,
          });
        });
      });
    }).catch((err) => {
      let errMsg = Utils.getErrorMsg(err, true);
      if (!err.response || err.response.status !== 403) {
        toaster.danger(errMsg);
      }
      this.setState({
        isFileLoading: false,
      });
    });

    if (noRedirection) return;

    // update location
    let repoInfo = this.state.currentRepoInfo;
    let url = siteRoot + 'library/' + repoID + '/' + encodeURIComponent(repoInfo.repo_name) + Utils.encodePath(filePath);
    window.history.pushState({ url: url, path: filePath }, filePath, url);
  };

  showFileMetadata = (filePath, viewId) => {
    const repoID = this.props.repoID;
    const repoInfo = this.state.currentRepoInfo;
    this.setState({
      currentMode: METADATA_MODE,
      path: filePath,
      viewId: viewId,
    });
    const url = `${siteRoot}library/${repoID}/${encodeURIComponent(repoInfo.repo_name)}/?view=${encodeURIComponent(viewId)}`;
    window.history.pushState({ url: url, path: '' }, '', url);
  };

  hideMetadataView = (isSetRoot = false) => {
    const { repoID } = this.props;
    const { path, isHistory, isSettings, isTrash, isChat } = this.getInfoFromLocation(repoID);
    let mode = Cookies.get('seafile_view_mode') || LIST_MODE;
    if (isHistory) {
      mode = HISTORY_MODE;
    } else if (isSettings) {
      mode = SETTINGS_MODE;
    } else if (isTrash) {
      mode = TRASH_MODE;
    } else if (isChat && this.canUseAIChat()) {
      mode = CHAT_MODE;
    }
    this.setState({
      currentMode: mode,
      path: isSetRoot ? '/' : path,
      viewId: '',
      tagId: '',
      currentDirent: isSetRoot ? null : this.state.currentDirent,
    }, () => {
      if (!isSetRoot) return;
      this.showDir('/');
    });
  };

  showTagsView = (filePath, tagId) => {
    const repoID = this.props.repoID;
    const repoInfo = this.state.currentRepoInfo;
    this.setState({
      currentMode: TAGS_MODE,
      path: filePath,
      tagId: tagId,
      viewId: '',
    });
    const url = `${siteRoot}library/${repoID}/${encodeURIComponent(repoInfo.repo_name)}/?tag=${encodeURIComponent(tagId)}`;
    window.history.pushState({ url: url, path: '' }, '', url);
  };

  // List view columns
  enrichColumns = (metadata) => {
    if (!metadata?.columns) {
      if (this.state.enableMetadata && this.cachedColumns) {
        return this.cachedColumns;
      }
      return DIR_BASE_COLUMNS;
    }

    const normalizedColumns = normalizeColumns(metadata.columns);
    const validColumns = normalizedColumns
      .filter(col => LIST_VIEW_HIDDEN_COLUMNS_DEFAULT.includes(col.key))
      .sort((a, b) => LIST_VIEW_HIDDEN_COLUMNS_DEFAULT.indexOf(a.key) - LIST_VIEW_HIDDEN_COLUMNS_DEFAULT.indexOf(b.key));
    let columns = DIR_BASE_COLUMNS;
    if (validColumns.length > 0) {
      const baseColumnKeys = DIR_BASE_COLUMNS.map(col => col.key);
      const filteredValidColumns = validColumns.filter(col => !baseColumnKeys.includes(col.key));
      columns = [...columns, ...filteredValidColumns];
    }

    this.cachedColumns = columns.map(col => {
      const column = new Column(col);
      if (col.key === PRIVATE_COLUMN_KEY.FILE_NAME || col.key === PRIVATE_COLUMN_KEY.MTIME) {
        column.name = col.name;
      }
      return column;
    });

    return this.cachedColumns;
  };

  // Get all metadata columns for DirTableView (not filtered)
  getTableViewColumns = (metadata) => {
    if (!metadata?.columns) {
      // Use cached columns if available
      if (this.state.enableMetadata && this.cachedTableViewColumns) {
        return this.cachedTableViewColumns;
      }
      return DIR_BASE_COLUMNS;
    }

    // Filter metadata columns
    const normalizedColumns = normalizeColumns(metadata.columns);
    const filteredColumns = normalizedColumns.filter(col => !DIR_TABLE_NOT_DISPLAY_COLUMN_KEYS.includes(col.key));

    const originalColumns = [];
    const additionalColumns = [];

    filteredColumns.forEach(col => {
      if (DIR_TABLE_DEFAULT_METADATA_COLUMNS.includes(col.key)) {
        originalColumns.push(col);
      } else {
        additionalColumns.push(col);
      }
    });

    originalColumns.sort((a, b) => {
      return DIR_TABLE_DEFAULT_METADATA_COLUMNS.indexOf(a.key) - DIR_TABLE_DEFAULT_METADATA_COLUMNS.indexOf(b.key);
    });

    // Combine: original columns first, then additional metadata columns in their API order
    let cachedColumns = [...originalColumns, ...additionalColumns].map(col => new Column(col));

    // Apply saved column order if exists
    const savedOrder = this.state.tableViewColumnOrder;
    if (savedOrder && Array.isArray(savedOrder)) {
      const orderMap = new Map(savedOrder.map((key, index) => [key, index]));
      cachedColumns.sort((a, b) => {
        const indexA = orderMap.has(a.key) ? orderMap.get(a.key) : Infinity;
        const indexB = orderMap.has(b.key) ? orderMap.get(b.key) : Infinity;
        return indexA - indexB;
      });
    }

    this.cachedTableViewColumns = cachedColumns;
    return this.cachedTableViewColumns;
  };

  // Apply column order to a list of columns
  applyColumnOrder = (columns, order) => {
    if (!order || !Array.isArray(order) || order.length === 0) {
      return columns;
    }
    const orderMap = new Map(order.map((key, index) => [key, index]));
    const orderedColumns = [...columns];
    orderedColumns.sort((a, b) => {
      const indexA = orderMap.has(a.key) ? orderMap.get(a.key) : Infinity;
      const indexB = orderMap.has(b.key) ? orderMap.get(b.key) : Infinity;
      return indexA - indexB;
    });
    return orderedColumns;
  };

  enrichDirentListWithMetadata = (direntList, metadata) => {
    if (!metadata?.rows) {
      return direntList.map(item => new Dirent(item));
    }

    const getDirentMetadataKey = (name, isDir) => `${isDir ? 'dir' : 'file'}:${name}`;
    const cachedDirentMap = new Map(this.state.direntList.map(dirent => [getDirentMetadataKey(dirent.name, dirent.type !== 'file'), dirent]));
    const metadataMap = new Map();

    const { rows } = metadata;
    rows.forEach(record => {
      const filename = record[PRIVATE_COLUMN_KEY.FILE_NAME];
      if (filename) {
        metadataMap.set(getDirentMetadataKey(filename, record[PRIVATE_COLUMN_KEY.IS_DIR]), record);
      }
    });

    return direntList.map(item => {
      const enrichedItem = { ...item };
      const isDir = item.type !== 'file';

      const metadataInfo = metadataMap.get(getDirentMetadataKey(item.name, isDir));
      if (metadataInfo) {
        Object.keys(metadataInfo).forEach(key => {
          if (!enrichedItem.metadata) {
            enrichedItem.metadata = {};
          }
          enrichedItem.metadata[key] = metadataInfo[key];
          return;
        });
      } else {
        const cachedDirent = cachedDirentMap.get(getDirentMetadataKey(item.name, isDir));
        // Fallback to cached dirent metadata
        if (cachedDirent?.metadata) {
          const { _name, ...restMetadata } = cachedDirent.metadata;
          enrichedItem.metadata = restMetadata;
        }
        enrichedItem[PRIVATE_COLUMN_KEY.ID] = cachedDirent?.metadata?.[PRIVATE_COLUMN_KEY.ID] || '';
        enrichedItem[PRIVATE_COLUMN_KEY.FILE_CREATOR] = cachedDirent?.metadata?.[PRIVATE_COLUMN_KEY.FILE_CREATOR] || username;
        enrichedItem[PRIVATE_COLUMN_KEY.FILE_MODIFIER] = cachedDirent?.metadata?.[PRIVATE_COLUMN_KEY.FILE_MODIFIER] || username;
        enrichedItem[PRIVATE_COLUMN_KEY.FILE_STATUS] = cachedDirent?.metadata?.[PRIVATE_COLUMN_KEY.FILE_STATUS] || '';
        enrichedItem[PRIVATE_COLUMN_KEY.TAGS] = cachedDirent?.metadata?.[PRIVATE_COLUMN_KEY.TAGS] || [];
      }

      return new Dirent(enrichedItem);
    });
  };

  loadDirentList = async (path, directoryScroll) => {
    const { repoID } = this.props;
    const { sortBy, sortOrder } = this.state;
    const request = {};
    this.direntListRequest = request;
    const isCurrentRequest = () => this.direntListRequest === request && this.props.repoID === repoID;

    this.setState({
      isDirentListLoading: true,
      direntList: [],
      path,
    });

    try {
      const direntRes = await seafileAPI.listDir(repoID, path, {
        with_thumbnail: true,
      });
      if (!isCurrentRequest()) return;

      const {
        dirent_list,
        user_perm: userPerm,
        dir_id: dirID,
        metadata,
      } = direntRes.data;

      const columns = this.enrichColumns(metadata);
      const tableViewColumns = this.getTableViewColumns(metadata);
      const enrichedDirentList = this.enrichDirentListWithMetadata(dirent_list, metadata);
      const direntList = Utils.sortDirents(enrichedDirentList, sortBy, sortOrder);

      this.setState({
        pathExist: true,
        userPerm,
        isDirentListLoading: false,
        direntList,
        dirID,
        path,
        columns,
        tableViewColumns,
        metadata,
        isSessionExpired: false,
        currentDirent: null,
        detailDirent: null,
      }, () => {
        if (!isCurrentRequest()) return;
        if (directoryScroll) {
          window.requestAnimationFrame(() => {
            if (!isCurrentRequest() || this.state.path !== path || this.state.currentMode !== directoryScroll.mode) return;
            const scrollElement = this.dirColumnViewRef.current?.getDirectoryScrollElement();
            if (scrollElement) scrollElement.scrollTop = directoryScroll.top;
          });
        }
        if (this.state.currentRepoInfo.is_admin) {
          if (this.foldersSharedOut) {
            this.identifyFoldersSharedOut();
          } else {
            this.foldersSharedOut = [];
            seafileAPI.getAllRepoFolderShareInfo(repoID).then(res => {
              res.data.share_info_list.forEach(item => {
                if (this.foldersSharedOut.indexOf(item.path) === -1) {
                  this.foldersSharedOut.push(item.path);
                }
              });
              this.identifyFoldersSharedOut();
            });
          }
        }
      });

    } catch (err) {
      if (!isCurrentRequest()) return;
      Utils.getErrorMsg(err, true);
      if (err.response && err.response.status === 403) {
        this.setState({ isDirentListLoading: false, userPerm: '' });
        return;
      }
      this.setState({
        isDirentListLoading: false,
        pathExist: false,
      });
    }
  };

  identifyFoldersSharedOut = () => {
    const { path, direntList } = this.state;
    if (this.foldersSharedOut.length == 0) {
      return;
    }
    direntList.forEach(dirent => {
      if (dirent.type == 'dir' && this.foldersSharedOut.indexOf(Utils.joinPath(path, dirent.name) + '/') !== -1) {
        dirent.has_been_shared_out = true;
      }
    });
    this.setState({
      direntList: direntList
    });
  };

  updateMoveCopyTreeNode = (path) => {
    let repoID = this.props.repoID;

    let tree = this.state.treeData.clone();
    let node = tree.getNodeByPath(path);

    // for node not loaded, such as a deep folder '/vv/aa'
    if (!node) { // node: null
      return false;
    }

    let nodeChildren = node.children.map(item => item.object);
    let nodeChildrenNames = nodeChildren.map(item => item.name);

    seafileAPI.listDir(repoID, path).then(res => {
      let newDirentList = res.data.dirent_list;
      let newAddedDirents = newDirentList.filter(item => {
        return !nodeChildrenNames.includes(item.name);
      });

      let updatedTree = tree.clone();
      newAddedDirents.forEach(item => {
        const node = this.createTreeNode(item.name, item.type);
        updatedTree = treeHelper.addNodeToParentByPath(updatedTree, node, path);
      });
      this.setState({ treeData: updatedTree });
    }).catch(error => {
      let errMessage = Utils.getErrorMsg(error);
      toaster.danger(errMessage);
    });
  };

  async getAsyncCopyMoveProgress() {
    let { asyncOperationType, asyncCopyMoveTaskId } = this.state;
    try {
      let data;
      if (!asyncCopyMoveTaskId) {
        data = { successful: true };
      } else {
        let res = await seafileAPI.queryAsyncOperationProgress(asyncCopyMoveTaskId);
        data = res.data;
      }
      if (!this.isCopyMoveProgressPolling || asyncCopyMoveTaskId !== this.state.asyncCopyMoveTaskId) {
        return;
      }

      if (data.failed) {
        let message = gettext('Failed to move files to another library.');
        if (asyncOperationType === 'copy') {
          message = gettext('Failed to copy files to another library.');
        }
        this.stopAsyncCopyMoveProgress();
        this.onAsyncMoveComplete = null;
        this.crossRepoMoveInfo = null;
        toaster.danger(message);
        this.setState({
          asyncOperationProgress: 0,
          isCopyMoveProgressDialogShow: false,
        }, this.flushPendingRepoUpdate);
        return;
      }

      if (data.canceled) {
        this.stopAsyncCopyMoveProgress();
        this.onAsyncMoveComplete = null;
        this.crossRepoMoveInfo = null;
        this.setState({
          asyncOperationProgress: 0,
          isCopyMoveProgressDialogShow: false,
        }, this.flushPendingRepoUpdate);
        return;
      }

      if (data.successful) {
        this.stopAsyncCopyMoveProgress();
        const moveInfo = this.crossRepoMoveInfo && this.crossRepoMoveInfo.taskId === asyncCopyMoveTaskId
          ? this.crossRepoMoveInfo
          : null;
        const onAsyncMoveComplete = moveInfo ? this.onAsyncMoveComplete : null;
        this.crossRepoMoveInfo = null;
        this.onAsyncMoveComplete = null;
        this.setState({
          asyncOperationProgress: 0,
          isCopyMoveProgressDialogShow: false,
        }, () => {
          if (asyncOperationType === 'move' && moveInfo) {
            const { srcRepoId, srcParentDir, dstRepoId, dstParentDir, dirents, isBatchOperation } = moveInfo;
            if (this.props.repoID === srcRepoId && dirents.length) {
              const direntPaths = dirents.map(name => Utils.joinPath(srcParentDir, name));
              if (this.state.isTreePanelShown) {
                if (isBatchOperation) {
                  this.deleteTreeNodes(direntPaths);
                } else {
                  this.deleteTreeNode(direntPaths[0]);
                }
              }
              if (this.state.path === srcParentDir) {
                if (isBatchOperation) {
                  this.moveDirents(dirents);
                } else {
                  this.moveDirent(direntPaths[0]);
                }
              }
            }

            if (onAsyncMoveComplete) {
              onAsyncMoveComplete();
            }

            // Update starred files path for cross-repo move
            seafileAPI.updateBatchMoveItemPath(srcRepoId, srcParentDir, dstRepoId, dstParentDir, dirents).catch(() => {
              // Silently ignore errors, starred files update is not critical
            });
          }

          let message = gettext('Successfully moved files to another library.');
          if (asyncOperationType === 'copy') {
            message = gettext('Successfully copied files to another library.');
          }
          toaster.success(message);
          this.flushPendingRepoUpdate();
        });
        return;
      }
      // init state: total is 0
      let asyncOperationProgress = !data.total ? 0 : parseInt((data.done / data.total * 100).toFixed(2));

      this.setState({ asyncOperationProgress: asyncOperationProgress });
      this.copyMoveProgressTimer = setTimeout(() => {
        this.copyMoveProgressTimer = null;
        this.getAsyncCopyMoveProgress();
      }, 2000);
    } catch (error) {
      if (!this.isCopyMoveProgressPolling || asyncCopyMoveTaskId !== this.state.asyncCopyMoveTaskId) {
        return;
      }

      this.stopAsyncCopyMoveProgress();
      this.onAsyncMoveComplete = null;
      this.crossRepoMoveInfo = null;
      this.setState({
        asyncOperationProgress: 0,
        isCopyMoveProgressDialogShow: false,
      }, this.flushPendingRepoUpdate);
    }
  }

  startAsyncCopyMoveProgress = () => {
    this.stopAsyncCopyMoveProgress();
    this.isCopyMoveProgressPolling = true;
    this.getAsyncCopyMoveProgress();
  };

  stopAsyncCopyMoveProgress = () => {
    this.isCopyMoveProgressPolling = false;
    if (this.copyMoveProgressTimer !== null) {
      clearTimeout(this.copyMoveProgressTimer);
      this.copyMoveProgressTimer = null;
    }
  };

  cancelCopyMoveDirent = () => {
    let taskId = this.state.asyncCopyMoveTaskId;
    seafileAPI.cancelCopyMoveOperation(taskId);

    this.onAsyncMoveComplete = null;
    this.crossRepoMoveInfo = null;
    let direntList = this.state.direntList;
    this.setState({ direntList: direntList.slice(0) });
  };

  onMoveProgressDialogToggle = () => {
    this.stopAsyncCopyMoveProgress();
    let { asyncOperationProgress } = this.state;
    if (asyncOperationProgress !== 100) {
      this.cancelCopyMoveDirent();
    } else {
      this.onAsyncMoveComplete = null;
      this.crossRepoMoveInfo = null;
    }

    this.setState({
      asyncOperationProgress: 0,
      isCopyMoveProgressDialogShow: false,
    }, this.flushPendingRepoUpdate);
  };

  updateRecentlyUsedList = (repo, destPath) => {
    const recentlyUsed = JSON.parse(localStorage.getItem(RECENTLY_USED_LIST_KEY)) || [];
    const updatedRecentlyUsed = [{ repo_id: repo.repo_id, path: destPath }, ...recentlyUsed];

    const filteredRecentlyUsed = updatedRecentlyUsed.filter((item, index, self) =>
      index === self.findIndex(t => (
        t.repo_id === item.repo_id && t.path === item.path
      ))
    );

    if (filteredRecentlyUsed.length > 10) {
      filteredRecentlyUsed.pop(); // Limit to 10 recent directories
    }

    localStorage.setItem(RECENTLY_USED_LIST_KEY, JSON.stringify(filteredRecentlyUsed));
  };

  // toolbar operations
  onMoveItems = (destRepo, destDirentPath, byDialog = false) => {
    let repoID = this.props.repoID;
    let selectedDirentList = this.state.selectedDirentList;
    const srcParentDir = this.state.path;

    let dirNames = this.getSelectedDirentNames();
    let direntPaths = this.getSelectedDirentPaths();

    seafileAPI.moveDir(repoID, destRepo.repo_id, destDirentPath, srcParentDir, dirNames).then(res => {
      if (repoID !== destRepo.repo_id) {
        this.pendingRepoUpdate = null;
        this.onAsyncMoveComplete = null;
        // Store cross-repo move info for updating starred files after successful move
        this.crossRepoMoveInfo = {
          taskId: res.data.task_id,
          isBatchOperation: true,
          srcRepoId: repoID,
          srcParentDir: srcParentDir,
          dstRepoId: destRepo.repo_id,
          dstParentDir: destDirentPath,
          dirents: dirNames
        };
        this.setState({
          asyncCopyMoveTaskId: res.data.task_id,
          asyncOperatedFilesLength: selectedDirentList.length,
          asyncOperationProgress: 0,
          asyncOperationType: 'move',
          isCopyMoveProgressDialogShow: true,
          isCrossRepoMove: repoID !== destRepo.repo_id,
        }, () => {
          // After moving successfully, delete related files
          this.startAsyncCopyMoveProgress();
        });
      }

      if (repoID === destRepo.repo_id) {
        this.moveDirents(dirNames);

        if (this.state.isTreePanelShown) {
          const updatedTree = treeHelper.moveNodeListByPaths(this.state.treeData, direntPaths, destDirentPath);

          const destNode = updatedTree.getNodeByPath(destDirentPath);
          if (destNode) {
            const sortedChildren = Utils.sortDirents(
              destNode.children.map(n => n.object),
              'name',
              'asc'
            ).map(dirent => {
              return destNode.children.find(n => n.object.name === dirent.name);
            });

            destNode.children = sortedChildren;
          }

          this.setState({ treeData: updatedTree });
        }

        // show tip message if move to current repo
        let message = Utils.getMoveSuccessMessage(dirNames);
        toaster.success(message);
      }

      if (byDialog) {
        this.updateRecentlyUsedList(destRepo, destDirentPath);
      }

    }).catch((error) => {
      if (!error.response.data.lib_need_decrypt) {
        let errMessage = Utils.getErrorMsg(error);
        if (errMessage === gettext('Error')) {
          errMessage = Utils.getCopyFailedMessage(dirNames);
        }
        toaster.danger(errMessage);
      } else {
        this.setState({
          libNeedDecryptWhenMove: true,
          destRepoWhenCopyMove: destRepo,
          destDirentPathWhenCopyMove: destDirentPath,
        });
      }
    });
  };

  onCopyItems = (destRepo, destDirentPath, byDialog = false) => {
    let repoID = this.props.repoID;
    let selectedDirentList = this.state.selectedDirentList;

    let dirNames = this.getSelectedDirentNames();
    seafileAPI.copyDir(repoID, destRepo.repo_id, destDirentPath, this.state.path, dirNames).then(res => {
      this.onSelectedDirentListUpdate([]);
      if (repoID !== destRepo.repo_id) {
        this.setState({
          asyncCopyMoveTaskId: res.data.task_id,
          asyncOperatedFilesLength: selectedDirentList.length,
          asyncOperationProgress: 0,
          asyncOperationType: 'copy',
          isCopyMoveProgressDialogShow: true
        }, () => {
          this.startAsyncCopyMoveProgress();
        });
      }

      if (repoID === destRepo.repo_id) {
        if (this.state.isTreePanelShown) {
          this.updateMoveCopyTreeNode(destDirentPath);
        }

        if (destDirentPath === this.state.path) {
          this.loadDirentList(this.state.path);
        }

        // show tip message if copy to current repo
        let message = Utils.getCopySuccessfulMessage(dirNames);
        toaster.success(message);
      }

      if (byDialog) {
        this.updateRecentlyUsedList(destRepo, destDirentPath);
      }
    }).catch((error) => {
      if (!error.response.data.lib_need_decrypt) {
        let errMessage = Utils.getErrorMsg(error);
        if (errMessage === gettext('Error')) {
          errMessage = Utils.getCopyFailedMessage(dirNames);
        }
        toaster.danger(errMessage);
      } else {
        this.setState({
          libNeedDecryptWhenCopy: true,
          destRepoWhenCopyMove: destRepo,
          destDirentPathWhenCopyMove: destDirentPath,
        });
      }
    });
  };

  restoreDeletedDirents = (commitID, paths, e) => {
    const { repoID } = this.props;
    e.preventDefault();
    toaster.closeAll();
    seafileAPI.restoreDirents(repoID, commitID, paths).then(res => {
      const { success, failed } = res.data;
      success.forEach(dirent => {
        let name = Utils.getFileName(dirent.path);
        let parentPath = Utils.getDirName(dirent.path);
        if (!dirent.is_dir) {
          if (this.state.isTreePanelShown) {
            this.addNodeToTree(name, parentPath, 'file');
          }
          if (parentPath === this.state.path && !this.state.isViewFile) {
            this.addDirent(name, 'file');
            if (Utils.imageCheck(name)) {
              this.props.eventBus.dispatch(EVENT_BUS_TYPE.RESTORE_IMAGE);
            }
          }
        } else {
          if (this.state.isTreePanelShown) {
            this.addNodeToTree(name, parentPath, 'dir');
          }
          if (parentPath === this.state.path && !this.state.isViewFile) {
            this.addDirent(name, 'dir');
          }
        }
      });

      if (success.length) {
        let msg = success.length > 1 ? gettext('Restored {name} and {n} other items') :
          gettext('Restored {name}');
        msg = msg.replace('{name}', success[0].path.split('/').pop())
          .replace('{n}', success.length - 1);
        toaster.success(msg);
      }

      if (failed.length) {
        let msg = failed.length > 1 ? gettext('Failed to restore {name} and {n} other items') :
          gettext('Failed to restore {name}');
        msg = msg.replace('{name}', failed[0].path.split('/').pop())
          .replace('{n}', failed.length - 1);
        toaster.danger(msg);
      }
    }).catch((error) => {
      let errMessage = Utils.getErrorMsg(error);
      toaster.danger(errMessage);
    });
  };

  onDeleteItems = () => {
    let repoID = this.props.repoID;
    let direntPaths = this.getSelectedDirentPaths();
    let dirNames = this.getSelectedDirentNames();

    this.setState({ currentDirent: null, detailDirent: null });
    seafileAPI.deleteMultipleDirents(repoID, this.state.path, dirNames).then(res => {
      this.deleteItemsAjaxCallback(direntPaths, dirNames);

      let msg = '';
      if (direntPaths.length > 1) {
        msg = gettext('Successfully deleted {name} and {n} other items.');
        msg = msg.replace('{name}', dirNames[0]);
        msg = msg.replace('{n}', dirNames.length - 1);
      } else {
        msg = gettext('Successfully deleted {name}.');
        msg = msg.replace('{name}', dirNames[0]);
      }
      const successTipWithUndo = (
        <>
          <span>{msg}</span>
          <a className="action-link p-0" href="#" onClick={this.restoreDeletedDirents.bind(this, res.data.commit_id, direntPaths)}>{gettext('Undo')}</a>
        </>
      );
      toaster.success(successTipWithUndo, { duration: 5 });
    }).catch((error) => {
      let errMessage = Utils.getErrorMsg(error);
      if (errMessage === gettext('Error')) {
        errMessage = gettext('Failed to delete {name} and {n} other items.');
        errMessage = errMessage.replace('{name}', dirNames[0]);
        errMessage = errMessage.replace('{n}', dirNames.length - 1);
      }
      toaster.danger(errMessage);
    });
  };

  removeFromRecentlyUsed = (repoID, path) => {
    const recentlyUsed = JSON.parse(localStorage.getItem(RECENTLY_USED_LIST_KEY)) || [];
    const updatedRecentlyUsed = recentlyUsed.filter(item =>
      !(item.repo_id === repoID && item.path === path)
    );
    localStorage.setItem(RECENTLY_USED_LIST_KEY, JSON.stringify(updatedRecentlyUsed));
  };

  onAddFolder = (dirPath, options = {}) => {
    const { successCallback = () => { } } = options;
    let repoID = this.props.repoID;
    seafileAPI.createDir(repoID, dirPath).then(() => {
      let name = Utils.getFileName(dirPath);
      let parentPath = Utils.getDirName(dirPath);

      if (this.state.isTreePanelShown) {
        this.addNodeToTree(name, parentPath, 'dir');
      }

      if (parentPath === this.state.path && !this.state.isViewFile) {
        this.addDirent(name, 'dir');
      }

      successCallback();
    }).catch((error) => {
      let errMessage = Utils.getErrorMsg(error);
      toaster.danger(errMessage);
    });
  };

  onAddFile = (filePath) => {
    let repoID = this.props.repoID;
    seafileAPI.createFile(repoID, filePath).then(res => {
      let name = Utils.getFileName(filePath);
      let parentPath = Utils.getDirName(filePath);
      if (this.state.isTreePanelShown) {
        this.addNodeToTree(name, parentPath, 'file');
      }
      if (parentPath === this.state.path && !this.state.isViewFile) {
        this.addDirent(name, 'file', res.data.size);
      }
    }).catch((error) => {
      let errMessage = Utils.getErrorMsg(error);
      toaster.danger(errMessage);
    });
  };

  switchToHistoryView = () => {
    this.setState({
      currentMode: HISTORY_MODE,
      path: '/',
      isDirentDetailShow: false,
      isDirentSelected: false,
    });
  };

  switchToChatView = () => {
    if (!this.canUseAIChat()) {
      return;
    }
    const repoInfo = this.state.currentRepoInfo;
    const url = siteRoot + 'library/' + repoInfo.repo_id + '/' + encodeURIComponent(repoInfo.repo_name) + '/?chat=true&path=/';
    window.history.pushState({}, '', url);

    this.setState({
      currentMode: CHAT_MODE,
      path: '/',
      isDirentDetailShow: false,
      isDirentSelected: false,
    });
  };

  switchToSettingsView = (isMigrationTipShown) => {
    const repoInfo = this.state.currentRepoInfo;
    const url = siteRoot + 'library/' + repoInfo.repo_id + '/' + encodeURIComponent(repoInfo.repo_name) + '/?settings=true';
    window.history.pushState({}, '', url);

    this.setState({
      currentMode: SETTINGS_MODE,
      isMigrationTipShown,
      path: '/',
      isDirentDetailShow: false,
      isDirentSelected: false,
    });
  };

  switchToTagsView = (tagId) => {
    const filePath = `/${PRIVATE_FILE_TYPE.TAGS_PROPERTIES}/${tagId}`;
    this.setState({
      isDirentDetailShow: false,
      isDirentSelected: false,
    });
    this.showTagsView(filePath, tagId);
  };

  switchToTrashView = () => {
    if (location.href.indexOf('?trash=true') > -1) {
      setTimeout(() => {
        const eventBus = EventBus.getInstance();
        eventBus.dispatch(EVENT_BUS_TYPE.REFRESH_TRASH);
      });
    }

    const repoInfo = this.state.currentRepoInfo;
    const url = siteRoot + 'library/' + repoInfo.repo_id + '/' + encodeURIComponent(repoInfo.repo_name) + '/?trash=true&path=/';
    window.history.pushState({}, '', url);

    this.setState({
      currentMode: TRASH_MODE,
      path: '/',
      isDirentDetailShow: false,
      isDirentSelected: false,
    });
  };

  updateTrashPath = (trashItem) => {
    const { trash_path, is_trash_folder, obj_name } = trashItem;
    const path = is_trash_folder ? trash_path : '/' + obj_name;
    let repoInfo = this.state.currentRepoInfo;
    let url = siteRoot + 'library/' + repoInfo.repo_id + '/' + encodeURIComponent(repoInfo.repo_name) + '/?trash=true&path=' + Utils.encodePath(path);

    window.history.pushState({}, '', url);

    this.setState({
      currentMode: TRASH_MODE,
      path: '/',
      isDirentDetailShow: false,
      isDirentSelected: false,
    });
  };

  onTrashPathClick = (path) => {
    let repoInfo = this.state.currentRepoInfo;
    let url = siteRoot + 'library/' + repoInfo.repo_id + '/' + encodeURIComponent(repoInfo.repo_name) + '/?trash=true&path=' + Utils.encodePath(path);

    window.history.pushState({}, '', url);

    this.setState({
      currentMode: TRASH_MODE,
      path: '/',
      isDirentDetailShow: false,
      isDirentSelected: false,
    });
  };

  switchViewMode = (mode) => {
    if (mode === this.state.currentMode) {
      return;
    }

    Cookies.set('seafile_view_mode', mode);
    let path = this.state.path;
    if (this.state.isTreePanelShown && this.state.isViewFile) {
      path = Utils.getDirName(path);
      this.setState({
        path: path,
        isViewFile: false,
      });
      let repoInfo = this.state.currentRepoInfo;

      let url = siteRoot + 'library/' + repoInfo.repo_id + '/' + encodeURIComponent(repoInfo.repo_name) + Utils.encodePath(path);
      window.history.pushState({ url: url, path: path }, path, url);
    }

    if (this.state.isTreePanelShown) {
      this.loadSidePanel(this.state.path);
    }
    this.isNeedUpdateHistoryState = false;
    this.setState({ currentMode: mode, isDirentSelected: false });
    this.showDir(path);
  };

  onSearchedClick = (item) => {
    if (item.repo_id !== this.props.repoID) {
      this.openSearchedNewTab(item);
    }
    let path = item.is_dir ? item.path.slice(0, item.path.length - 1) : item.path;
    if (this.state.currentPath === path) {
      return;
    }
    if (this.state.isTreePanelShown) {
      // load sidePanel
      let index = -1;
      let paths = Utils.getPaths(path);
      for (let i = 0; i < paths.length; i++) {
        // eslint-disable-next-line
        let node = this.state.treeData.getNodeByPath(node);
        if (!node) {
          index = i;
          break;
        }
      }
      if (index === -1) { // all the data has been loaded already.
        let node = this.state.treeData.getNodeByPath(path);
        this.setState({ currentNode: node });
      } else {
        this.loadNodeAndParentsByPath(path);
      }
    }

    if (item.is_dir) {
      this.setState({ currentMode: Cookies.get('seafile_view_mode') || LIST_MODE });
      this.showDir(path);
    } else {
      this.openSearchedNewTab(item);
    }

  };

  openSearchedNewTab = (item) => {
    let path = item.is_dir ? item.path.slice(0, item.path.length - 1) : item.path;
    let url = siteRoot + 'lib/' + item.repo_id + '/file' + Utils.encodePath(path);
    let isWeChat = Utils.isWeChat();
    if (!isWeChat) {
      let newWindow = window.open('about:blank');
      newWindow.location.href = url;
    } else {
      location.href = url;
    }
  };

  onMainNavBarClick = (nodePath) => {
    this.resetSelected({ path: nodePath });
    if (this.state.isTreePanelShown) {
      let tree = this.state.treeData.clone();
      let node = tree.getNodeByPath(nodePath);
      tree.expandNode(node);
      this.setState({ treeData: tree, currentNode: nodePath !== '/' ? node : null });
    }

    this.showDir(nodePath);
  };

  onLinkClick = (link) => {
    const url = link;
    let repoID = this.props.repoID;
    if (Utils.isInternalMarkdownLink(url, repoID)) {
      let path = Utils.getPathFromInternalMarkdownLink(url, repoID);
      this.showFile(path);
    } else if (Utils.isInternalDirLink(url, repoID)) {
      let path = Utils.getPathFromInternalDirLink(url, repoID);
      this.showDir(path);
    } else {
      window.open(url);
    }
  };

  // list&tree operations
  onMainPanelItemRename = (dirent, newName) => {
    let path = Utils.joinPath(this.state.path, dirent.name);
    this.renameItem(path, dirent.isDir(), newName);
  };

  onMainPanelItemDelete = (dirent) => {
    this.updateCurrentNotExistDirent(dirent);
    let path = Utils.joinPath(this.state.path, dirent.name);
    this.deleteItem(path, dirent.isDir());
  };

  onDeleteCurrentFolder = () => {
    this.deleteItem(this.state.path, true);
  };

  onRenameTreeNode = (node, newName) => {
    this.renameItem(node.path, node.object.isDir(), newName);
  };

  onDeleteTreeNode = (node) => {
    this.deleteItem(node.path, node.object.isDir());
  };

  renameItem = (path, isDir, newName) => {
    let repoID = this.props.repoID;
    if (isDir) {
      seafileAPI.renameDir(repoID, path, newName).then(() => {
        this.renameItemAjaxCallback(path, newName);
      }).catch((error) => {
        let errMessage = Utils.getErrorMsg(error);
        if (errMessage === gettext('Error')) {
          let name = Utils.getFileName(path);
          errMessage = gettext('Renaming {name} failed').replace('{name}', name);
        }
        toaster.danger(errMessage);
      });
    } else {
      seafileAPI.renameFile(repoID, path, newName).then(() => {
        this.renameItemAjaxCallback(path, newName);
      }).catch((error) => {
        let errMessage = '';
        if (error.response.status == 403 && error.response.data && error.response.data['error_msg']) {
          errMessage = error.response.data['error_msg'];
        } else {
          errMessage = Utils.getErrorMsg(error);
        }
        if (errMessage === gettext('Error')) {
          let name = Utils.getFileName(path);
          errMessage = gettext('Renaming {name} failed').replace('{name}', name);
        }
        toaster.danger(errMessage);
      });
    }
  };

  renameItemAjaxCallback = (path, newName) => {
    if (this.state.isTreePanelShown) {
      this.renameTreeNode(path, newName);
    }
    this.renameDirent(path, newName);
  };

  toggleDeleteFolderDialog = () => {
    this.setState({ isDeleteFolderDialogOpen: !this.state.isDeleteFolderDialogOpen });
  };

  deleteFolder = () => {
    const { repoID } = this.props;
    const { folderToDelete: path } = this.state;
    seafileAPI.deleteDir(repoID, path).then((res) => {
      this.deleteItemAjaxCallback(path, true);
      let name = Utils.getFileName(path);
      var msg = gettext('Successfully deleted {name}').replace('{name}', name);
      const successTipWithUndo = (
        <>
          <span>{msg}</span>
          <a className="action-link p-0" href="#" onClick={this.restoreDeletedDirents.bind(this, res.data.commit_id, [path])}>{gettext('Undo')}</a>
        </>
      );
      toaster.success(successTipWithUndo, { duration: 5 });
    }).catch((error) => {
      let errMessage = Utils.getErrorMsg(error);
      if (errMessage === gettext('Error')) {
        let name = Utils.getFileName(path);
        errMessage = gettext('Failed to delete {name}').replace('{name}', name);
      }
      toaster.danger(errMessage);
    });
  };

  deleteItem(path, isDir) {
    let repoID = this.props.repoID;
    if (isDir) {
      this.setState({ folderToDelete: path }, () => {
        this.toggleDeleteFolderDialog();
      });
    } else {
      seafileAPI.deleteFile(repoID, path).then((res) => {
        this.deleteItemAjaxCallback(path, isDir);
        let name = Utils.getFileName(path);
        var msg = gettext('Successfully deleted {name}').replace('{name}', name);
        const successTipWithUndo = (
          <>
            <span>{msg}</span>
            <a className="action-link p-0" href="#" onClick={this.restoreDeletedDirents.bind(this, res.data.commit_id, [path])}>{gettext('Undo')}</a>
          </>
        );
        toaster.closeAll();
        toaster.success(successTipWithUndo, { duration: 5 });
      }).catch((error) => {
        let errMessage = Utils.getErrorMsg(error);
        if (errMessage === gettext('Error')) {
          let name = Utils.getFileName(path);
          errMessage = gettext('Failed to delete {name}').replace('{name}', name);
        }
        toaster.danger(errMessage);
      });
    }
  }

  deleteItemAjaxCallback(path) {
    if (this.state.isTreePanelShown) {
      this.deleteTreeNode(path);
    }
    this.deleteDirent(path);
    this.removeFromRecentlyUsed(this.props.repoID, path);
  }

  deleteItemsAjaxCallback = (direntPaths, dirNames) => {
    if (this.state.isTreePanelShown) {
      this.deleteTreeNodes(direntPaths);
    }
    this.deleteDirents(dirNames);
    this.removeFromRecentlyUsed(this.props.repoID, this.state.path);
  };

  // list operations
  moveItemsAjaxCallback = (repoID, targetRepo, dirent, moveToDirentPath, nodeParentPath, taskId, byDialog = false, options = {}) => {
    const isCurrentRepo = repoID === this.props.repoID;
    const {
      isBatchOperation = false,
      batchFileNames = [],
      customMessage = null,
      onAsyncMoveComplete = null,
    } = options;

    const dirName = dirent.name;
    const direntPath = Utils.joinPath(nodeParentPath, dirName);

    if (repoID !== targetRepo.repo_id) {
      this.pendingRepoUpdate = null;
      const operatedFilesLength = isBatchOperation ? batchFileNames.length : 1;
      // Store cross-repo move info for updating starred files after successful move
      const srcDirents = isBatchOperation ? batchFileNames : [dirName];
      this.crossRepoMoveInfo = {
        taskId,
        isBatchOperation,
        srcRepoId: repoID,
        srcParentDir: nodeParentPath,
        dstRepoId: targetRepo.repo_id,
        dstParentDir: moveToDirentPath,
        dirents: srcDirents
      };
      this.onAsyncMoveComplete = onAsyncMoveComplete;
      this.setState({
        asyncCopyMoveTaskId: taskId,
        asyncOperatedFilesLength: operatedFilesLength,
        asyncOperationProgress: 0,
        asyncOperationType: 'move',
        isCopyMoveProgressDialogShow: true,
        isCrossRepoMove: repoID !== targetRepo.repo_id,
      }, () => {
        this.startAsyncCopyMoveProgress();
      });
      if (byDialog) {
        this.updateRecentlyUsedList(targetRepo, moveToDirentPath);
      }
      return;
    }

    if (isCurrentRepo) {
      this.updateCurrentNotExistDirent(dirent);
    }

    if (isCurrentRepo && repoID === targetRepo.repo_id) {
      if (moveToDirentPath === this.state.path) {
        this.setState({
          selectedDirentList: [],
          isDirentSelected: false,
          isAllDirentSelected: false,
          lastSelectedIndex: null,
        });
        this.loadDirentList(this.state.path);
      } else if (nodeParentPath === this.state.path) {
        if (isBatchOperation) {
          this.moveDirents(batchFileNames);
        } else {
          this.moveDirent(direntPath, moveToDirentPath);
        }
      }
    }

    if (isCurrentRepo && this.state.isTreePanelShown) {
      if (isBatchOperation) {
        const direntPaths = batchFileNames.map(fileName => Utils.joinPath(nodeParentPath, fileName));
        this.deleteTreeNodes(direntPaths, () => {
          if (repoID === this.props.repoID && repoID === targetRepo.repo_id) {
            this.updateMoveCopyTreeNode(moveToDirentPath);
          }
        });
      } else {
        this.deleteTreeNode(direntPath, () => {
          if (repoID === this.props.repoID && repoID === targetRepo.repo_id) {
            this.updateMoveCopyTreeNode(moveToDirentPath);
          }
        });
      }
    }

    let message;

    if (customMessage) {
      message = customMessage;
    } else if (isBatchOperation && batchFileNames.length > 1) {
      message = gettext('Successfully moved {name} and {n} other items');
      message = message.replace('{name}', batchFileNames[0])
        .replace('{n}', batchFileNames.length - 1);
    } else {
      message = gettext('Successfully moved {name}.');
      message = message.replace('{name}', dirName);
    }

    toaster.success(message);

    if (byDialog) {
      this.updateRecentlyUsedList(targetRepo, moveToDirentPath);
    }

    if (repoID === targetRepo.repo_id) {
      this.moveDirent(direntPath, moveToDirentPath);
    }
  };

  onMoveItem = (destRepo, dirent, moveToDirentPath, nodeParentPath, byDialog = false) => {
    let repoID = this.props.repoID;
    // just for view list state
    let dirName = dirent.name;
    if (!nodeParentPath) {
      nodeParentPath = this.state.path;
    }

    seafileAPI.moveDir(repoID, destRepo.repo_id, moveToDirentPath, nodeParentPath, dirName).then(res => {
      this.moveItemsAjaxCallback(repoID, destRepo, dirent, moveToDirentPath, nodeParentPath, res.data.task_id, byDialog);
    }).catch((error) => {
      if (!error.response.data.lib_need_decrypt) {
        let errMessage = Utils.getErrorMsg(error);
        if (errMessage === gettext('Error')) {
          errMessage = gettext('Failed to move {name}.');
          errMessage = errMessage.replace('{name}', dirName);
        }
        toaster.danger(errMessage);
        return;
      }
      this.setState({
        libNeedDecryptWhenMove: true,
        destRepoWhenCopyMove: destRepo,
        destDirentPathWhenCopyMove: moveToDirentPath,
        copyMoveSingleItem: true,
        srcDirentWhenCopyMove: dirent,
        srcNodeParentPathWhenCopyMove: nodeParentPath,
      });
    });
  };

  copyItemsAjaxCallback = (repoID, targetRepo, dirent, copyToDirentPath, nodeParentPath, taskId, byDialog = false, options = {}) => {
    this.onSelectedDirentListUpdate([]);

    const {
      isBatchOperation = false,
      batchFileNames = [],
      customMessage = null
    } = options;

    if (repoID !== targetRepo.repo_id) {
      this.pendingRepoUpdate = null;
      const operatedFilesLength = isBatchOperation ? batchFileNames.length : 1;
      this.setState({
        asyncCopyMoveTaskId: taskId,
        asyncOperatedFilesLength: operatedFilesLength,
        asyncOperationProgress: 0,
        asyncOperationType: 'copy',
        isCopyMoveProgressDialogShow: true
      }, () => {
        this.startAsyncCopyMoveProgress();
      });
      if (byDialog) {
        this.updateRecentlyUsedList(targetRepo, copyToDirentPath);
      }
      return;
    }

    if (this.state.isTreePanelShown) {
      this.updateMoveCopyTreeNode(copyToDirentPath);
    }

    if (copyToDirentPath === nodeParentPath && this.state.currentMode !== METADATA_MODE && this.state.currentMode !== TAGS_MODE) {
      this.loadDirentList(this.state.path);
    }

    const dirName = dirent.name;
    let message;

    if (customMessage) {
      message = customMessage;
    } else if (isBatchOperation && batchFileNames.length > 1) {
      message = gettext('Successfully copied {name} and {n} other items');
      message = message.replace('{name}', batchFileNames[0])
        .replace('{n}', batchFileNames.length - 1);
    } else {
      message = gettext('Successfully copied %(name)s.');
      message = message.replace('%(name)s', dirName);
    }

    toaster.success(message);

    if (byDialog) {
      this.updateRecentlyUsedList(targetRepo, copyToDirentPath);
    }
  };

  onCopyItem = (destRepo, dirent, copyToDirentPath, nodeParentPath, byDialog = false) => {
    let repoID = this.props.repoID;
    // just for view list state
    let dirName = dirent.name;
    if (!nodeParentPath) {
      nodeParentPath = this.state.path;
    }

    seafileAPI.copyDir(repoID, destRepo.repo_id, copyToDirentPath, nodeParentPath, dirName).then(res => {
      this.copyItemsAjaxCallback(repoID, destRepo, dirent, copyToDirentPath, nodeParentPath, res.data.task_id || null, byDialog);
    }).catch((error) => {
      if (!error.response.data.lib_need_decrypt) {
        let errMessage = Utils.getErrorMsg(error);
        if (errMessage === gettext('Error')) {
          errMessage = gettext('Failed to copy %(name)s');
          errMessage = errMessage.replace('%(name)s', dirName);
        }
        toaster.danger(errMessage);
      } else {
        this.setState({
          libNeedDecryptWhenCopy: true,
          destRepoWhenCopyMove: destRepo,
          destDirentPathWhenCopyMove: copyToDirentPath,
          copyMoveSingleItem: true,
          srcDirentWhenCopyMove: dirent,
          srcNodeParentPathWhenCopyMove: nodeParentPath,
        });
      }
    });
  };

  convertFileAjaxCallback = ({ newName, parentDir, size, path, error }) => {
    if (error) {
      let errMessage = Utils.getErrorMsg(error);
      if (errMessage === gettext('Error')) {
        const name = Utils.getFileName(path);
        errMessage = gettext('Failed to convert {name}.').replace('{name}', name);
      }
      toaster.danger(errMessage, { 'id': 'conversion' });
      return;
    }
    const new_path = parentDir + '/' + newName;
    const parentPath = Utils.getDirName(new_path);
    if (this.state.isTreePanelShown) {
      this.addNodeToTree(newName, parentPath, 'file');
    }
    this.addDirent(newName, 'file', size);
    const message = gettext('Successfully converted the file.');
    toaster.success(message, { 'id': 'conversion' });
  };

  onConvertItem = (dirent, dstType) => {
    let path = Utils.joinPath(this.state.path, dirent.name);
    let repoID = this.props.repoID;
    toaster.notifyInProgress(gettext('Converting, please wait...'), { 'id': 'conversion' });
    seafileAPI.convertFile(repoID, path, dstType).then((res) => {
      const newFileName = res.data.obj_name;
      const parentDir = res.data.parent_dir;
      this.convertFileAjaxCallback({ newName: newFileName, parentDir, size: res.data.size });
    }).catch((error) => {
      this.convertFileAjaxCallback({ path, error });
    });

  };

  onDirentClick = (clickedDirent, event) => {
    this.setState({
      currentDirent: clickedDirent && clickedDirent.isActive ? null : clickedDirent,
      detailDirent: null,
    });
    const { direntList, selectedDirentList, lastSelectedIndex } = this.state;
    if (clickedDirent) {
      const clickedIndex = direntList.findIndex(dirent => dirent.name === clickedDirent.name);

      let newSelectedDirentList = [...selectedDirentList];
      const isCtrlOrMetaKeyPressed = event && (event.ctrlKey || event.metaKey);
      const isShiftKeyPressed = event && event.shiftKey;

      if (isCtrlOrMetaKeyPressed) {
        // Ctrl (Cmd on Mac) key is pressed: Toggle selection of the clicked item
        const isSelected = newSelectedDirentList.some(dirent => dirent.name === clickedDirent.name);
        if (isSelected) {
          newSelectedDirentList = newSelectedDirentList.filter(dirent => dirent.name !== clickedDirent.name);
        } else {
          newSelectedDirentList.push(clickedDirent);
        }
      } else if (isShiftKeyPressed && lastSelectedIndex !== null) {
        // Shift key is pressed: Select or unselect items based on the clicked index
        const firstSelectedIndex = direntList.findIndex(dirent => dirent.name === newSelectedDirentList[0].name);
        if (clickedIndex < firstSelectedIndex) {
          // Selected all the items between the clicked item and the first selected item
          const rangeSelectedDirents = direntList.slice(clickedIndex, firstSelectedIndex + 1);
          const rangeSelectedNames = new Set(rangeSelectedDirents.map(dirent => dirent.name));
          newSelectedDirentList = [
            ...newSelectedDirentList.filter(dirent => rangeSelectedNames.has(dirent.name)),
            ...rangeSelectedDirents
          ];
        } else if (clickedIndex >= firstSelectedIndex && clickedIndex < lastSelectedIndex) {
          // Unselect items between clicked item and the last selected item
          const rangeSelectedDirents = direntList.slice(firstSelectedIndex, clickedIndex + 1);
          const rangeSelectedNames = new Set(rangeSelectedDirents.map(dirent => dirent.name));
          newSelectedDirentList = newSelectedDirentList.filter(dirent => rangeSelectedNames.has(dirent.name));
        } else {
          // Select all items between the first selected and the clicked item
          const rangeStart = Math.min(firstSelectedIndex, clickedIndex);
          const rangeEnd = Math.max(firstSelectedIndex, clickedIndex);
          const rangeSelectedDirents = direntList.slice(rangeStart, rangeEnd + 1);

          // Merge the new range selection with the existing selection
          const rangeSelectedNames = new Set(rangeSelectedDirents.map(dirent => dirent.name));
          newSelectedDirentList = [
            ...newSelectedDirentList.filter(dirent => !rangeSelectedNames.has(dirent.name)),
            ...rangeSelectedDirents
          ];
        }
      } else {
        newSelectedDirentList = [clickedDirent];
      }

      this.setState(prevState => {
        const newDirentList = prevState.direntList.map(dirent => {
          dirent.isSelected = newSelectedDirentList.some(selected => selected.name === dirent.name);
          return dirent;
        });

        const updatedSelectedDirents = newSelectedDirentList.map(selected =>
          newDirentList.find(dirent => dirent.name === selected.name)
        );

        return {
          direntList: newDirentList,
          isDirentSelected: updatedSelectedDirents.length > 0,
          isAllDirentSelected: updatedSelectedDirents.length === newDirentList.length,
          selectedDirentList: updatedSelectedDirents,
          lastSelectedIndex: clickedIndex,
        };
      });
    } else {
      this.setState({
        direntList: direntList.map(dirent => {
          dirent.isSelected = false;
          return dirent;
        }),
        isDirentSelected: false,
        isAllDirentSelected: false,
        selectedDirentList: [],
        lastSelectedIndex: null,
      });
    }
  };

  onSelectedDirentListUpdate = (newSelectedDirentList, lastSelectedIndex = null) => {
    let currentDirent = null;
    if (newSelectedDirentList.length === 1) {
      currentDirent = newSelectedDirentList[0];
    } else if (lastSelectedIndex !== null && lastSelectedIndex >= 0 && lastSelectedIndex < this.state.direntList.length) {
      currentDirent = this.state.direntList[lastSelectedIndex];
    }

    this.setState({
      direntList: this.state.direntList.map(dirent => {
        dirent.isSelected = newSelectedDirentList.some(selectedDirent => selectedDirent.name === dirent.name);
        return dirent;
      }),
      isDirentSelected: newSelectedDirentList.length > 0,
      selectedDirentList: newSelectedDirentList,
      lastSelectedIndex: lastSelectedIndex,
      isAllDirentSelected: newSelectedDirentList.length === this.state.direntList.length,
      currentDirent,
      detailDirent: null,
    });
  };

  onItemClick = (dirent) => {
    this.resetSelected(dirent);
    let repoID = this.props.repoID;
    let direntPath = Utils.joinPath(this.state.path, dirent.name);
    if (dirent.isDir()) { // is dir
      if (this.state.isTreePanelShown) {
        this.loadTreeNodeByPath(direntPath);
      }
      this.showDir(direntPath);
    } else { // is file
      let url = siteRoot + 'lib/' + repoID + '/file' + Utils.encodePath(direntPath);
      if (dirent.is_sdoc_revision && dirent.revision_id) {
        url = siteRoot + 'lib/' + repoID + '/revisions/' + dirent.revision_id + '/';
      }
      let isWeChat = Utils.isWeChat();
      if (!isWeChat) {
        window.open(url);
      } else {
        location.href = url;
      }
    }
  };

  onDirentSelected = (dirent, event) => {
    this.setState({
      currentDirent: dirent && dirent.isActive ? null : dirent,
      detailDirent: null,
    });

    const { direntList, lastSelectedIndex, selectedDirentList } = this.state;
    const clickedDirentIndex = dirent ? direntList.findIndex((currDirent) => currDirent.name === dirent.name) : -1;
    const clickedDirent = clickedDirentIndex > -1 ? direntList[clickedDirentIndex] : null;
    let nextSelectedIndex = null;
    if (clickedDirent && !clickedDirent.isSelected) {
      nextSelectedIndex = clickedDirentIndex;
    }

    let nextDirentList = direntList;
    if (event && event.shiftKey && lastSelectedIndex !== null && nextSelectedIndex !== null) {
      // select multiple files with shift key
      const start = Math.min(lastSelectedIndex, nextSelectedIndex);
      const end = Math.max(lastSelectedIndex, nextSelectedIndex);
      const direntListInRange = direntList.slice(start, end + 1);
      if (direntListInRange.length > 0) {
        const nameDirentSelectedMap = selectedDirentList.reduce((currNameDirentSelectedMap, currDirent) => {
          return { ...currNameDirentSelectedMap, [currDirent.name]: true };
        }, {});
        const nameDirentSelectingMap = direntListInRange.reduce((currNameDirentSelectingMap, currDirent) => {
          return { ...currNameDirentSelectingMap, [currDirent.name]: true };
        }, {});
        nextDirentList = direntList.map((currDirent) => {
          const newDirent = currDirent.clone();
          if (nameDirentSelectedMap[currDirent.name] || nameDirentSelectingMap[currDirent.name]) {
            newDirent.isSelected = true;
          }
          return newDirent;
        });
      }
    } else {
      nextDirentList = direntList.map(item => {
        if (dirent && item.name === dirent.name) {
          item.isSelected = !item.isSelected;
        }
        return item;
      });
    }

    const nextSelectedDirentList = nextDirentList.filter(item => item.isSelected);
    if (nextSelectedDirentList.length) {
      this.setState({ isDirentSelected: true });
      if (nextSelectedDirentList.length === nextDirentList.length) {
        this.setState({
          isAllDirentSelected: true,
          direntList: nextDirentList,
          selectedDirentList: nextSelectedDirentList,
          lastSelectedIndex: nextSelectedIndex,
          detailDirent: null,
        });
      } else {
        this.setState({
          isAllDirentSelected: false,
          direntList: nextDirentList,
          selectedDirentList: nextSelectedDirentList,
          lastSelectedIndex: nextSelectedIndex,
          detailDirent: null,
        });
      }
    } else {
      this.setState({
        isDirentSelected: false,
        isAllDirentSelected: false,
        direntList: nextDirentList,
        selectedDirentList: [],
        lastSelectedIndex: nextSelectedIndex,
        currentDirent: null,
        detailDirent: null,
      });
    }
  };

  onAllDirentSelected = () => {
    this.setState(prevState => {
      const shouldUnselectAll = prevState.isAllDirentSelected || prevState.selectedDirentList.length > 0;
      const isAllDirentSelected = !shouldUnselectAll;
      const direntList = prevState.direntList.map(item => {
        item.isSelected = isAllDirentSelected;
        return item;
      });

      return {
        isDirentSelected: isAllDirentSelected,
        isAllDirentSelected: isAllDirentSelected,
        direntList: direntList,
        selectedDirentList: isAllDirentSelected ? [...direntList] : [],
        currentDirent: shouldUnselectAll ? null : prevState.currentDirent,
        detailDirent: shouldUnselectAll ? null : prevState.detailDirent,
      };
    });
  };

  onFileTagChanged = (dirent, direntPath) => {
    let repoID = this.props.repoID;
    seafileAPI.listFileTags(repoID, direntPath).then(res => {
      let fileTags = res.data.file_tags.map(item => {
        return new FileTag(item);
      });

      if (this.state.isViewFile) {
        this.setState({ fileTags: fileTags });
      } else {
        this.updateDirent(dirent, { file_tags: fileTags });
      }
    }).catch(error => {
      let errMessage = Utils.getErrorMsg(error);
      toaster.danger(errMessage);
    });

    this.updateUsedRepoTags();
  };

  onFileUploadSuccess = (direntObject) => {
    let dirent = null;
    const isExist = this.state.direntList.some(item => item.name === direntObject.name && item.type === direntObject.type);
    if (isExist) {
      dirent = this.state.direntList.find(dirent => dirent.name === direntObject.name && dirent.type === direntObject.type);
      const mtime = dayjs.unix(direntObject.mtime).fromNow();
      dirent && this.updateDirent(dirent, { mtime });
    } else {
      // use current dirent parent's permission as it's permission
      direntObject.permission = this.state.userPerm;
      direntObject.modifier_email = username;
      if (this.state.enableMetadata) {
        direntObject.metadata = {
          _file_creator: username,
          _file_ctime: dayjs.unix(direntObject.mtime).format('YYYY-MM-DD HH:mm:ss'),
        };
      }
      dirent = new Dirent(direntObject);

      this.setState(prevState => ({
        direntList: direntObject.type === 'dir' ? [dirent, ...prevState.direntList] : [...prevState.direntList, dirent]
      }));
    }

    // Ensure tree reflects new dirents even if repo-update refreshed list earlier.
    if (this.state.isTreePanelShown) {
      const parentPath = this.state.path;
      const nodePath = Utils.joinPath(parentPath, direntObject.name);
      if (direntObject.type === 'dir') {
        const tree = this.state.treeData.clone();
        const nodeExists = !!tree.getNodeByPath(nodePath);
        if (!nodeExists) {
          this.addNodeToTree(direntObject.name, parentPath, 'dir');
        }
      }
    }
  };

  addDirent = (name, type, size) => {
    let direntList = this.state.direntList;
    // The notification server may have received the 'repo-update' message and setState the direntList.
    // So this file may already be in the direntList, we check if it has a duplicate name to avoid inserting new file repeatedly.
    if (direntList.some(item => item.name === name)) {
      return;
    }
    let item = this.createDirent(name, type, size);
    direntList.push(item);
    const sortedDirentList = Utils.sortDirents(direntList, this.state.sortBy, this.state.sortOrder);
    this.setState({ direntList: sortedDirentList });
  };

  renameDirent = (direntPath, newName) => {
    let repoID = this.props.repoID;
    let parentPath = Utils.getDirName(direntPath);
    let newDirentPath = Utils.joinPath(parentPath, newName);
    if (direntPath === this.state.path) {
      // the renamed item is current viewed item
      // example: direntPath = /A/B/C, state.path = /A/B/C

      this.setState({ path: newDirentPath });
      let repoInfo = this.state.currentRepoInfo;
      let url = siteRoot + 'library/' + repoID + '/' + encodeURIComponent(repoInfo.repo_name) + newDirentPath;
      window.history.replaceState({ url: url, path: newDirentPath }, newDirentPath, url);
    } else if (Utils.isChildPath(direntPath, this.state.path)) {
      // example: direntPath = /A/B/C/D, state.path = /A/B/C
      let oldName = Utils.getFileName(direntPath);
      let direntList = this.state.direntList.map(item => {
        if (item.name === oldName) {
          item.name = newName;

          if (Utils.isSdocFile(item.name) && enableThumbnailServer) {
            const path = Utils.encodePath(Utils.joinPath(parentPath, newName));
            const thumbnailURL = `thumbnail/${repoID}/${thumbnailSizeForOriginal}${path}`;
            item.encoded_thumbnail_src = thumbnailURL;
          }
        }
        return item;
      });
      this.setState({ direntList: direntList });
    } else if (Utils.isAncestorPath(direntPath, this.state.path)) {
      // example: direntPath = /A/B, state.path = /A/B/C
      let newPath = Utils.renameAncestorPath(this.state.path, direntPath, newDirentPath);
      this.setState({ path: newPath });

      let repoInfo = this.state.currentRepoInfo;
      let url = siteRoot + 'library/' + repoID + '/' + encodeURIComponent(repoInfo.repo_name) + newPath;
      window.history.replaceState({ url: url, path: newPath }, newPath, url);
    }
  };

  deleteDirent(direntPath) {
    const { path } = this.state;
    if (direntPath === path || path.startsWith(direntPath + '/')) {
      const parentPath = Utils.getDirName(direntPath);
      this.setState(({ isTreePanelShown, treeData }) => ({
        currentNode: isTreePanelShown && parentPath !== '/' ? treeData.getNodeByPath(parentPath) : null,
      }));
      this.showDir(parentPath);
    } else if (Utils.isChildPath(direntPath, path)) {
      // The deleted item is inside current path
      let name = Utils.getFileName(direntPath);
      let direntList = this.state.direntList.filter(item => {
        return item.name !== name;
      });
      this.recalculateSelectedDirents([name], direntList);
      this.setState({ direntList: direntList });
    }
    // else do nothing
  }

  // only one scene: The deleted items are inside current path
  deleteDirents = (direntNames) => {
    let direntList = this.state.direntList.filter(item => {
      return direntNames.indexOf(item.name) === -1;
    });
    this.recalculateSelectedDirents(direntNames, direntList);
    this.setState({ direntList: direntList });
  };

  moveDirent = (direntPath, moveToDirentPath = null) => {
    let name = Utils.getFileName(direntPath);
    if (moveToDirentPath === this.state.path) {
      this.loadDirentList(this.state.path);
      return;
    }
    if (!Utils.isChildPath(direntPath, this.state.path)) {
      return;
    }
    let direntList = this.state.direntList.filter(item => {
      return item.name !== name;
    });
    this.recalculateSelectedDirents([name], direntList);
    this.setState({ direntList: direntList, currentDirent: null, detailDirent: null });
  };

  // only one scene: The moved items are inside current path
  moveDirents = (direntNames) => {
    let direntList = this.state.direntList.filter(item => {
      return direntNames.indexOf(item.name) === -1;
    });
    this.recalculateSelectedDirents(direntNames, direntList);
    this.setState({
      direntList: direntList,
      selectedDirentList: [],
      isDirentSelected: false,
      isAllDirentSelected: false,
      currentDirent: null,
      detailDirent: null,
    });
  };

  // Unified single entry point for updating dirents
  // Format: updateDirent(dirent, { key: value })
  // Batch : updateDirent(dirent, { key1: value1, key2: value2 })
  updateDirent = (dirent, updates) => {
    if (!dirent || !updates || typeof updates !== 'object') {
      return;
    }

    // Apply updates to state
    let newDirentList = this.state.direntList.map(item => {
      if (item.name === dirent.name) {
        Object.keys(updates).forEach(key => {
          item[key] = updates[key];
        });
      }
      return item;
    });
    this.setState({ direntList: newDirentList });
  };

  updateDirentMetadata = (direntName, updateData) => {
    const { direntList } = this.state;
    const dirent = direntList.find(d => d.name === direntName);
    if (!dirent) return;

    this.setState(prevState => {
      const newDirentList = prevState.direntList.map(d => {
        if (d.name === direntName) {
          return new Dirent({
            ...d,
            metadata: {
              ...d.metadata,
              ...updateData
            }
          });
        }
        return d;
      });

      const newState = { direntList: newDirentList };

      if (prevState.currentDirent && prevState.currentDirent.name === direntName) {
        newState.currentDirent = new Dirent({
          ...prevState.currentDirent,
          metadata: {
            ...prevState.currentDirent.metadata,
            ...updateData
          }
        });
      }

      if (prevState.detailDirent && prevState.detailDirent.name === direntName) {
        newState.detailDirent = new Dirent({
          ...prevState.detailDirent,
          metadata: {
            ...prevState.detailDirent.metadata,
            ...updateData
          }
        });
      }

      return newState;
    });
  };

  onModifyRowHeight = (rowHeight) => {
    if (!this.props.repoID) return;
    localStorage.setItem(getDirTableRowHeightKey(this.props.repoID), rowHeight);
    this.setState({ rowHeight: rowHeight });
  };

  onHiddenColumnKeys = (colKeys) => {
    localStorage.setItem(getDirHiddenColumnKeys(this.props.repoID), JSON.stringify(colKeys));
    this.setState({ hiddenColumnKeys: colKeys });
  };

  onHiddenTableViewColumnKeys = (colKeys) => {
    localStorage.setItem(getDirTableHiddenColumnKeys(this.props.repoID), JSON.stringify(colKeys));
    this.setState({ hiddenTableViewColumnKeys: colKeys });
  };

  onTableViewColumnOrder = (source, target) => {
    const { tableViewColumns, tableViewColumnOrder } = this.state;
    if (!tableViewColumns || tableViewColumns.length === 0) return;

    // Handle both string keys (from HideColumn) and objects (from SFTable header)
    const sourceKey = typeof source === 'string' ? source : source.key;
    const targetKey = typeof target === 'string' ? target : target.key;

    // Build current order from tableViewColumnOrder or from current tableViewColumns keys
    const currentOrder = tableViewColumnOrder || tableViewColumns.map(col => col.key);

    const newOrder = [...currentOrder];
    const sourceIndex = newOrder.indexOf(sourceKey);
    const targetIndex = newOrder.indexOf(targetKey);

    if (sourceIndex === -1 || targetIndex === -1 || sourceIndex === targetIndex) return;

    // Remove source first, then insert at target's position
    newOrder.splice(sourceIndex, 1);
    newOrder.splice(targetIndex, 0, sourceKey);

    const newTableViewColumns = this.applyColumnOrder(tableViewColumns, newOrder);

    setDirTableColumnOrder(this.props.repoID, newOrder);
    this.setState({
      tableViewColumnOrder: newOrder,
      tableViewColumns: newTableViewColumns,
    });
  };

  onColumnDataModified = async (key, data, isLocal = false) => {
    const { repoID } = this.props;
    const updatedColumns = this.state.columns.map(column => {
      if (column.key === key) {
        return new Column({ ...column, data });
      }
      return column;
    });
    this.setState({ columns: updatedColumns });

    // sync columns in details
    if (!isLocal) {
      await metadataAPI.modifyColumnData(repoID, key, data);
      if (this.state.isDirentDetailShow && window?.sfMetadataContext?.eventBus) {
        window.sfMetadataContext.eventBus.dispatch(EVENT_BUS_TYPE.LOCAL_COLUMN_DATA_CHANGED, key, data);
      }
    }
  };

  updateTreeNode = (path, keys, values) => {
    let tree = this.state.treeData.clone();
    let node = tree.getNodeByPath(path);
    tree.updateNode(node, keys, values);
    this.setState({
      treeData: tree,
    });
  };

  // tree operations
  loadTreeNodeByPath = (path) => {
    let repoID = this.props.repoID;
    let tree = this.state.treeData.clone();
    let node = tree.getNodeByPath(path);
    if (!node.isLoaded) {
      seafileAPI.listDir(repoID, node.path).then(res => {
        this.addResponseListToNode(res.data.dirent_list, node);
        let parentNode = tree.getNodeByPath(node.parentNode.path);
        parentNode.isExpanded = true;
        this.setState({
          treeData: tree,
          currentNode: node
        });
      }).catch(error => {
        let errMessage = Utils.getErrorMsg(error);
        toaster.danger(errMessage);
      });
    } else {
      let parentNode = tree.getNodeByPath(node.parentNode.path);
      parentNode.isExpanded = true;
      this.setState({ treeData: tree, currentNode: node }); // tree
    }
  };

  loadNodeAndParentsByPath = (path) => {
    let repoID = this.props.repoID;
    let tree = this.state.treeData.clone();
    if (Utils.isMarkdownFile(path)) {
      path = Utils.getDirName(path);
    }
    seafileAPI.listDir(repoID, path, { with_parents: true }).then(res => {
      const { dirent_list: direntList, user_perm } = res.data;
      let results = {};
      for (let i = 0; i < direntList.length; i++) {
        let object = direntList[i];
        let parentDir = object.parent_dir;
        let key = parentDir === '/' ? '/' : parentDir.slice(0, parentDir.length - 1);
        if (!results[key]) {
          results[key] = [];
        }
        results[key].push(object);
      }
      for (let key in results) {
        let node = tree.getNodeByPath(key);
        if (!node.isLoaded) {
          this.addResponseListToNode(results[key], node);
        }
      }
      this.setState({
        isTreeDataLoading: false,
        treeData: tree,
        currentNode: tree.getNodeByPath(path),
        userPerm: user_perm,
      });
    }).catch(() => {
      this.setState({ isLoadFailed: true });
    });
  };

  onTreeNodeClick = (node) => {
    this.resetSelected(node);
    let repoID = this.props.repoID;

    if (!this.state.pathExist) {
      this.setState({ pathExist: true });
    }

    if (node.object.isDir()) {
      this.setState({ currentNode: node, path: node.path });
      let isLoaded = node.isLoaded;
      if (!node.isLoaded) {
        let tree = this.state.treeData.clone();
        node = tree.getNodeByPath(node.path);
        seafileAPI.listDir(repoID, node.path).then(res => {
          this.addResponseListToNode(res.data.dirent_list, node);
          tree.collapseNode(node);
          this.setState({ treeData: tree });
        }).catch(error => {
          let errMessage = Utils.getErrorMsg(error);
          toaster.danger(errMessage);
        });
      }
      if (isLoaded && node.path === this.state.path) {
        if (node.isExpanded) {
          let tree = treeHelper.collapseNode(this.state.treeData, node);
          this.setState({ treeData: tree });
        } else {
          let tree = this.state.treeData.clone();
          node = tree.getNodeByPath(node.path);
          tree.expandNode(node);
          this.setState({ treeData: tree });
        }
      }
    }

    if (node.path === this.state.path) {
      return;
    }

    if (node.object.isDir()) { // isDir
      if (this.state.path.includes(PRIVATE_FILE_TYPE.FILE_EXTENDED_PROPERTIES) ||
        this.state.path.includes(PRIVATE_FILE_TYPE.TAGS_PROPERTIES)) {
        this.isNeedUpdateHistoryState = true;
      }
      this.showDir(node.path);
    } else {
      if (Utils.isFileMetadata(node?.object?.type)) {
        this.setState({ currentNode: null });
        if (node.path !== this.state.path) {
          this.showFileMetadata(node.path, node.view_id || '0000');
        }
      } else if (Utils.isTags(node?.object?.type)) {
        this.setState({ currentNode: null });
        if (node.path !== this.state.path) {
          this.showTagsView(node.path, node.tag_id);
        }
      } else {
        let url = siteRoot + 'lib/' + repoID + '/file' + Utils.encodePath(node.path);
        let dirent = node.object;
        if (dirent.is_sdoc_revision && dirent.revision_id) {
          url = siteRoot + 'lib/' + repoID + '/revisions/' + dirent.revision_id + '/';
        }
        window.open(url);
      }
    }
  };

  onTreeNodeCollapse = (node) => {
    let tree = treeHelper.collapseNode(this.state.treeData, node);
    this.setState({ treeData: tree });
  };

  onTreeNodeExpanded = (node) => {
    let repoID = this.props.repoID;
    let tree = this.state.treeData.clone();
    node = tree.getNodeByPath(node.path);
    if (!node.isLoaded) {
      seafileAPI.listDir(repoID, node.path).then(res => {
        this.addResponseListToNode(res.data.dirent_list, node);
        this.setState({ treeData: tree });
      }).catch(error => {
        let errMessage = Utils.getErrorMsg(error);
        toaster.danger(errMessage);
      });
    } else {
      tree.expandNode(node);
      this.setState({ treeData: tree });
    }
  };

  isTreeReady = (path = null) => {
    const { treeData, isTreeDataLoading } = this.state;
    if (isTreeDataLoading || !treeData || !treeData.root) return false;
    if (path) {
      const node = treeData.getNodeByPath(path);
      return node !== null;
    }
    return true;
  };

  addNodeToTree = (name, parentPath, type) => {
    if (!this.isTreeReady(parentPath)) return;
    let node = this.createTreeNode(name, type);
    let tree = treeHelper.addNodeToParentByPath(this.state.treeData, node, parentPath);
    this.setState({ treeData: tree });
  };

  renameTreeNode = (path, newName) => {
    let tree = treeHelper.renameNodeByPath(this.state.treeData, path, newName);
    const newPath = Utils.joinPath(Utils.getDirName(path), newName);
    const currentNode = path === this.state.currentNode?.path ? tree.getNodeByPath(newPath) : this.state.currentNode;
    this.setState({ treeData: tree, currentNode });
  };

  deleteTreeNode = (path, callback) => {
    let tree = treeHelper.deleteNodeByPath(this.state.treeData, path);
    this.setState({ treeData: tree }, () => {
      callback && callback();
    });
  };

  deleteTreeNodes = (paths, callback) => {
    let tree = treeHelper.deleteNodeListByPaths(this.state.treeData, paths);
    this.setState({ treeData: tree }, () => {
      callback && callback();
    });
  };

  moveTreeNode = (nodePath, moveToPath, moveToRepo, nodeName) => {
    let repoID = this.props.repoID;
    if (repoID !== moveToRepo.repo_id) {
      let tree = treeHelper.deleteNodeByPath(this.state.treeData, nodePath);
      this.setState({ treeData: tree });
      return;
    }
    let tree = treeHelper.moveNodeByPath(this.state.treeData, nodePath, moveToPath, nodeName);
    this.setState({ treeData: tree });
  };

  copyTreeNode = (nodePath, copyToPath, destRepo, nodeName) => {
    let repoID = this.props.repoID;
    if (repoID !== destRepo.repo_id) {
      return;
    }
    let tree = treeHelper.copyNodeByPath(this.state.treeData, nodePath, copyToPath, nodeName);
    this.setState({ treeData: tree });
  };

  createTreeNode(name, type) {
    let object = this.createDirent(name, type);
    return new TreeNode({ object });
  }

  createDirent(name, type, size) {
    // use current dirent parent's permission as it's permission
    const { userPerm: permission } = this.state;
    const mtime = new Date().getTime() / 1000;
    const obj = { name, type, mtime, size, permission };
    const dirent = new Dirent(obj);
    return dirent;
  }

  addResponseListToNode = (list, node) => {
    node.isLoaded = true;
    node.isExpanded = true;
    let direntList = list.map(item => {
      return new Dirent(item);
    });
    const sortBy = Cookies.get(SF_DIRECTORY_TREE_SORT_BY_KEY) || 'name';
    const sortOrder = Cookies.get(SF_DIRECTORY_TREE_SORT_ORDER_KEY) || 'asc';
    direntList = Utils.sortDirents(direntList, sortBy, sortOrder);

    let nodeList = direntList.map(object => {
      return new TreeNode({ object });
    });
    node.addChildren(nodeList);
  };

  getSelectedDirentPaths = () => {
    return this.state.selectedDirentList.map(selectedDirent => Utils.joinPath(this.state.path, selectedDirent.name));
  };

  getSelectedDirentNames = () => {
    return this.state.selectedDirentList.map(selectedDirent => selectedDirent.name);
  };

  resetSelected = (node) => {
    if (node.object?.type === 'file') return;
    const path = node.path || '';
    const currentMode = this.state.currentMode;
    let nextMode;
    if (currentMode === TAGS_MODE && path.startsWith('/' + PRIVATE_FILE_TYPE.TAGS_PROPERTIES + '/')) {
      nextMode = TAGS_MODE;
    } else if (currentMode === METADATA_MODE && path.startsWith('/' + PRIVATE_FILE_TYPE.FILE_EXTENDED_PROPERTIES + '/')) {
      nextMode = METADATA_MODE;
    } else {
      nextMode = Cookies.get('seafile_view_mode') || LIST_MODE;
    }

    this.setState({
      isDirentSelected: false,
      isAllDirentSelected: false,
      selectedDirentList: [],
      direntList: this.state.direntList.map(item => {
        item.isSelected = false;
        return item;
      }),
      currentMode: nextMode,
      currentDirent: null,
      detailDirent: null,
      currentNode: null,
    });
  };

  recalculateSelectedDirents = (unSelectNames, newDirentList) => {
    let selectedDirentList = this.state.selectedDirentList.slice(0);
    if (selectedDirentList.length > 0) {
      selectedDirentList = selectedDirentList.filter(item => {
        return !unSelectNames.includes(item.name);
      });
    }
    this.setState({
      selectedDirentList: selectedDirentList,
      isDirentSelected: selectedDirentList.length > 0,
      isAllDirentSelected: newDirentList.length ? selectedDirentList.length === newDirentList.length : false,
      detailDirent: selectedDirentList.length > 0 ? null : this.state.detailDirent,
    });
  };

  onLibDecryptDialog = () => {
    this.setState({ libNeedDecrypt: false });
    this.loadDirData(this.state.path);
  };

  onLibDecryptWhenCopyMove = () => {
    if (this.state.libNeedDecryptWhenCopy) {
      if (this.state.copyMoveSingleItem) {
        this.onCopyItem(this.state.destRepoWhenCopyMove, this.state.srcDirentWhenCopyMove, this.state.destDirentPathWhenCopyMove, this.state.srcNodeParentPathWhenCopyMove);
      } else {
        this.onCopyItems(this.state.destRepoWhenCopyMove, this.state.destDirentPathWhenCopyMove);
      }
      this.setState({
        libNeedDecryptWhenCopy: false,
        copyMoveSingleItem: false,
      });
    }
    if (this.state.libNeedDecryptWhenMove) {
      if (this.state.copyMoveSingleItem) {
        this.onMoveItem(this.state.destRepoWhenCopyMove, this.state.srcDirentWhenCopyMove, this.state.destDirentPathWhenCopyMove, this.state.srcNodeParentPathWhenCopyMove);
      } else {
        this.onMoveItems(this.state.destRepoWhenCopyMove, this.state.destDirentPathWhenCopyMove);
      }
      this.setState({
        libNeedDecryptWhenMove: false,
        copyMoveSingleItem: false,
      });
    }
  };

  sortItems = (sortBy, sortOrder) => {
    localStorage.setItem(DIR_SORT_BY_KEY, sortBy);
    localStorage.setItem(DIR_SORT_ORDER_KEY, sortOrder);

    const sortedDirentList = Utils.sortDirents(this.state.direntList, sortBy, sortOrder);
    this.setState({
      sortBy: sortBy,
      sortOrder: sortOrder,
      direntList: sortedDirentList,
    });
  };

  sortTreeNode = (sortBy, sortOrder) => {
    Cookies.set(SF_DIRECTORY_TREE_SORT_BY_KEY, sortBy);
    Cookies.set(SF_DIRECTORY_TREE_SORT_ORDER_KEY, sortOrder);
    const sortedTreeData = treeHelper.sortTreeNodes(this.state.treeData, sortBy, sortOrder);
    this.setState({
      treeData: sortedTreeData,
    });
  };

  onUploadFile = (e) => {
    e.nativeEvent.stopImmediatePropagation();
    this.uploader.onFileUpload();
  };

  onUploadFolder = (e) => {
    e.nativeEvent.stopImmediatePropagation();
    this.uploader.onFolderUpload();
  };

  onToolbarFileTagChanged = () => {
    let repoID = this.props.repoID;
    let filePath = this.state.path;
    seafileAPI.listFileTags(repoID, filePath).then(res => {
      let fileTags = res.data.file_tags.map(item => {
        return new FileTag(item);
      });

      this.setState({ fileTags: fileTags });
    }).catch(error => {
      let errMessage = Utils.getErrorMsg(error);
      toaster.danger(errMessage);
    });
  };

  unSelectDirent = () => {
    const direntList = this.state.direntList.map(item => {
      item.isSelected = false;
      return item;
    });
    this.setState({
      isDirentSelected: false,
      direntList,
      selectedDirentList: []
    });
    const dirent = null;
    this.onDirentSelected(dirent);
  };

  handleSubmit = (e) => {
    let options = {
      'share_type': 'personal',
      'from': this.state.currentRepoInfo.owner_email
    };
    seafileAPI.leaveShareRepo(this.props.repoID, options).then(res => {
      EventBus.getInstance().dispatch(EVENT_BUS_TYPE.SHARED_LIBRARIES_CHANGED);
      navigate(siteRoot + 'shared-libs/');
    }).catch((error) => {
      let errorMsg = Utils.getErrorMsg(error, true);
      toaster.danger(errorMsg);
    });

    e.preventDefault();
  };

  toggleTreePanel = () => {
    this.setState({
      isTreePanelShown: !this.state.isTreePanelShown
    }, () => {
      if (this.state.isTreePanelShown) {
        this.loadSidePanel(this.state.path);
      }
      localStorage.setItem(TREE_PANEL_STATE_KEY, String(this.state.isTreePanelShown));
    });
  };

  updatePath = (path) => {
    if (this.state.path === path) return;
    this.setState({ path });
  };

  toggleShowDirentToolbar = (isDirentSelected) => {
    this.setState({ isDirentSelected });
  };

  metadataStatusCallback = (status) => {
    const { enableTags, enableMetadata, enableAISummary } = status;
    const { repoID } = this.props;

    if (enableMetadata !== this.state.enableMetadata) {
      this.setState({ enableMetadata });
      if (!enableMetadata && repoID) {
        localStorage.removeItem(getDirHiddenColumnKeys(repoID));
      }
    }
    if (enableAISummary !== this.state.enableAISummary) {
      window.app.pageOptions.enableAISummary = enableAISummary;
      this.setState({ enableAISummary });
      if (!enableAISummary && this.state.currentMode === CHAT_MODE) {
        this.switchViewMode(Cookies.get('seafile_view_mode') || LIST_MODE);
      }
      if (enableAISummary && chatAndSearchAvailable && this.getInfoFromLocation(repoID).isChat) {
        this.setState({ currentMode: CHAT_MODE, path: '/', isDirentDetailShow: false, isDirentSelected: false });
      }
    }

    this.props.eventBus.dispatch(EVENT_BUS_TYPE.TAG_STATUS, enableTags);
  };

  tagsChangedCallback = (tags) => {
    this.props.eventBus.dispatch(EVENT_BUS_TYPE.TAGS_CHANGED, tags);
  };

  updateRepoInfo = (updatedData) => {
    this.setState({
      currentRepoInfo: { ...this.state.currentRepoInfo, ...updatedData }
    });
  };

  render() {
    const { repoID } = this.props;
    let { currentRepoInfo, userPerm, isCopyMoveProgressDialogShow, isDeleteFolderDialogOpen, errorMsg,
      path, usedRepoTags, isDirentSelected, currentMode, currentNode, viewId, rowHeight } = this.state;

    if (this.state.libNeedDecrypt) {
      return (
        <ModalPortal>
          <LibDecryptDialog
            repoID={repoID}
            onLibDecryptDialog={this.onLibDecryptDialog}
          />
        </ModalPortal>
      );
    }
    if (this.state.libNeedDecryptWhenCopy || this.state.libNeedDecryptWhenMove) {
      return (
        <ModalPortal>
          <LibDecryptDialog
            repoID={this.state.destRepoWhenCopyMove.repo_id}
            onLibDecryptDialog={this.onLibDecryptWhenCopyMove}
          />
        </ModalPortal>
      );
    }
    if (errorMsg) {
      return (
        <>
          <p className="error mt-6 text-center">{errorMsg}</p>
          <button type="submit" className="btn btn-primary submit" onClick={this.handleSubmit}>{gettext('Leave Share')}</button>
        </>
      );
    }
    if (!currentRepoInfo) {
      return '';
    }

    let enableDirPrivateShare = false;
    let showShareBtn = Utils.isHasPermissionToShare(currentRepoInfo, userPerm);
    let isRepoOwner = currentRepoInfo.owner_email === username;
    let isVirtual = currentRepoInfo.is_virtual;
    let isAdmin = currentRepoInfo.is_admin;
    if (!isVirtual && (isRepoOwner || isAdmin)) {
      enableDirPrivateShare = true;
    }

    let canUpload = true;
    const { isCustomPermission, customPermission } = Utils.getUserPermission(userPerm);
    if (isCustomPermission) {
      const { upload } = customPermission.permission;
      canUpload = upload;
    }
    const canDeleteCurrentFolder = this.state.pathExist && !this.state.isDirentListLoading &&
      !this.state.isViewFile && currentRepoInfo.status !== 'read-only';

    const isDesktop = Utils.isDesktop();
    let isRepoInfoBarShow = false;
    if (path === '/') {
      if (isDesktop && usedRepoTags.length !== 0) {
        isRepoInfoBarShow = true;
      }
    }

    let currentDirent = this.state.currentDirent;
    if (currentDirent instanceof Dirent) {
      currentDirent = currentDirent.toJson();
    }

    let detailDirent = this.state.detailDirent;
    if (detailDirent instanceof Dirent) {
      detailDirent = detailDirent.toJson();
    }

    let detailPath = this.state.path;
    const activeDetailDirent = this.state.selectedDirentList.length > 0 ? currentDirent : (detailDirent || currentDirent);
    if (!activeDetailDirent && currentMode !== METADATA_MODE && currentMode !== TAGS_MODE && this.state.selectedDirentList.length === 0) {
      detailPath = Utils.getDirName(this.state.path);
    }

    const isMetadataDetailPath = this.state.path.startsWith('/' + PRIVATE_FILE_TYPE.FILE_EXTENDED_PROPERTIES + '/') ||
      this.state.path.startsWith('/' + PRIVATE_FILE_TYPE.TAGS_PROPERTIES + '/');
    const fallbackFolderDetailDirent = !isMetadataDetailPath && !activeDetailDirent && this.state.path !== '/'
      ? (currentNode?.object || new Dirent({ name: Utils.getFileName(this.state.path), type: 'dir' }))
      : null;
    const renderedDetailDirent = activeDetailDirent || fallbackFolderDetailDirent || null;
    return (
      <FileOperationsProvider
        repoID={repoID}
        repoInfo={currentRepoInfo}
        enableDirPrivateShare={enableDirPrivateShare}
        isGroupOwnedRepo={this.state.isGroupOwnedRepo}
        eventBus={this.props.eventBus}
        onCreateFolder={this.onAddFolder}
        onCreateFile={this.onAddFile}
        onRename={this.onMainPanelItemRename}
        onMove={this.onMoveItems}
        onMoveItem={this.onMoveItem}
        onCopy={this.onCopyItems}
        onCopyItem={this.onCopyItem}
      >
        <DndProvider backend={HTML5Backend}>
          <MetadataStatusProvider
            repoID={repoID}
            repoInfo={currentRepoInfo}
            currentPath={path}
            hideMetadataView={this.hideMetadataView}
            statusCallback={this.metadataStatusCallback}
          >
            <MetadataMiddlewareProvider
              repoID={repoID}
              currentPath={path}
              repoInfo={currentRepoInfo}
              selectTagsView={this.onTreeNodeClick}
              tagsChangedCallback={this.tagsChangedCallback}
            >
              <MetadataProvider
                repoID={repoID}
                currentPath={path}
                repoInfo={currentRepoInfo}
                selectMetadataView={this.onTreeNodeClick}
              >
                <div className="main-panel-center flex-row">
                  <div className="cur-view-container">
                    {currentRepoInfo.status === 'read-only' && currentRepoInfo.archive_status !== 'archived' && (
                      <div className="readonly-tip-message">
                        {gettext('This library has been set to read-only by admin and cannot be updated.')}
                      </div>
                    )}
                    <div className="cur-view-path lib-cur-view-path">
                      <div className={classnames('cur-view-path-left',
                        {
                          'w-100': !isDesktop,
                          'animation-children': isDirentSelected
                        })}
                      >
                        {isDirentSelected ? (
                          [METADATA_MODE, TAGS_MODE, TRASH_MODE, CHAT_MODE].includes(currentMode) ? (
                            <ViewToolbar
                              repoID={repoID}
                              repoInfo={currentRepoInfo}
                              mode={currentMode}
                              path={path}
                              viewId={viewId}
                              updateCurrentDirent={this.updateCurrentDirent}
                            />
                          ) : (
                            <SelectedDirentsToolbar
                              repoID={this.props.repoID}
                              eventBus={this.props.eventBus}
                              path={this.state.path}
                              userPerm={userPerm}
                              repoEncrypted={this.state.repoEncrypted}
                              repoTags={this.state.repoTags}
                              selectedDirentList={this.state.selectedDirentList}
                              direntList={this.state.direntList}
                              onItemsDelete={this.onDeleteItems}
                              isRepoOwner={isRepoOwner}
                              currentRepoInfo={this.state.currentRepoInfo}
                              enableDirPrivateShare={enableDirPrivateShare}
                              updateDirent={this.updateDirent}
                              unSelectDirent={this.unSelectDirent}
                              onFilesTagChanged={this.onFileTagChanged}
                              showShareBtn={showShareBtn}
                              isGroupOwnedRepo={this.state.isGroupOwnedRepo}
                              showDirentDetail={this.showDirentDetail}
                              currentMode={this.state.currentMode}
                              onItemConvert={this.onConvertItem}
                              loadDirentList={this.loadDirentList}
                            />
                          )
                        ) : (
                          <CurDirPath
                            currentMode={this.state.currentMode}
                            currentRepoInfo={this.state.currentRepoInfo}
                            repoID={this.props.repoID}
                            repoName={this.state.currentRepoInfo.repo_name}
                            repoEncrypted={this.state.repoEncrypted}
                            isGroupOwnedRepo={this.state.isGroupOwnedRepo}
                            pathPrefix={this.props.pathPrefix}
                            currentPath={this.state.path}
                            userPerm={userPerm}
                            onTabNavClick={this.props.onTabNavClick}
                            onPathClick={this.onMainNavBarClick}
                            onTrashPathClick={this.onTrashPathClick}
                            fileTags={this.state.fileTags}
                            direntList={this.state.direntList}
                            sortBy={this.state.sortBy}
                            sortOrder={this.state.sortOrder}
                            sortItems={this.sortItems}
                            toggleTreePanel={this.toggleTreePanel}
                            isTreePanelShown={this.state.isTreePanelShown}
                            enableDirPrivateShare={enableDirPrivateShare}
                            showShareBtn={showShareBtn}
                            onUploadFile={this.onUploadFile}
                            onUploadFolder={this.onUploadFolder}
                            onDeleteFolder={canDeleteCurrentFolder ? this.onDeleteCurrentFolder : undefined}
                            fullDirentList={this.state.direntList}
                            filePermission={this.state.filePermission}
                            onFileTagChanged={this.onToolbarFileTagChanged}
                            repoTags={this.state.repoTags}
                            onItemMove={this.onMoveItem}
                            isDesktop={isDesktop}
                            eventBus={this.props.eventBus}
                            loadDirentList={this.loadDirentList}
                          />
                        )}
                      </div>
                      {isDesktop &&
                        <div className="cur-view-path-right py-1">
                          <DirTool
                            repoID={this.props.repoID}
                            currentRepoInfo={this.state.currentRepoInfo}
                            repoName={this.state.currentRepoInfo.repo_name}
                            userPerm={userPerm}
                            currentPath={path}
                            currentMode={this.state.currentMode}
                            switchViewMode={this.switchViewMode}
                            isCustomPermission={isCustomPermission}
                            sortBy={this.state.sortBy}
                            sortOrder={this.state.sortOrder}
                            sortItems={this.sortItems}
                            viewId={this.state.viewId}
                            viewType={this.props.viewType}
                            onToggleDetail={this.toggleDirentDetail}
                            onCloseDetail={this.closeDirentDetail}
                            eventBus={this.props.eventBus}
                            enableMetadata={this.state.enableMetadata}
                            columns={this.state.currentMode === TABLE_MODE ? this.state.tableViewColumns : this.state.columns}
                            hiddenColumnKeys={this.state.currentMode === TABLE_MODE ? this.state.hiddenTableViewColumnKeys : this.state.hiddenColumnKeys}
                            rowHeight={rowHeight}
                            modifyColumnOrder={this.onTableViewColumnOrder}
                          />
                        </div>
                      }
                    </div>
                    <div className='cur-view-content lib-content-container'>
                      {this.state.pathExist ?
                        <DirColumnView
                          ref={this.dirColumnViewRef}
                          isSidePanelFolded={this.props.isSidePanelFolded}
                          isTreePanelShown={this.state.isTreePanelShown}
                          isDirentDetailShow={this.state.isDirentDetailShow}
                          currentMode={this.state.currentMode}
                          isMigrationTipShown={this.state.isMigrationTipShown || isRepoInfoBarShow}
                          path={this.state.path}
                          repoID={this.props.repoID}
                          currentRepoInfo={this.state.currentRepoInfo}
                          enableAISummary={this.state.enableAISummary}
                          updateRepoInfo={this.updateRepoInfo}
                          isGroupOwnedRepo={this.state.isGroupOwnedRepo}
                          userPerm={userPerm}
                          enableDirPrivateShare={enableDirPrivateShare}
                          isTreeDataLoading={this.state.isTreeDataLoading}
                          treeData={this.state.treeData}
                          currentNode={this.state.currentNode}
                          onNodeClick={this.onTreeNodeClick}
                          onNodeCollapse={this.onTreeNodeCollapse}
                          onNodeExpanded={this.onTreeNodeExpanded}
                          onRenameNode={this.onRenameTreeNode}
                          onDeleteNode={this.onDeleteTreeNode}
                          isViewFile={this.state.isViewFile}
                          isFileLoading={this.state.isFileLoading}
                          filePermission={this.state.filePermission}
                          content={this.state.content}
                          viewId={this.state.viewId}
                          tagId={this.state.tagId}
                          lastModified={this.state.lastModified}
                          latestContributor={this.state.latestContributor}
                          onLinkClick={this.onLinkClick}
                          isRepoInfoBarShow={isRepoInfoBarShow}
                          repoTags={this.state.repoTags}
                          usedRepoTags={this.state.usedRepoTags}
                          updateUsedRepoTags={this.updateUsedRepoTags}
                          isDirentListLoading={this.state.isDirentListLoading}
                          direntList={this.state.direntList}
                          fullDirentList={this.state.direntList}
                          sortBy={this.state.sortBy}
                          sortOrder={this.state.sortOrder}
                          sortItems={this.sortItems}
                          onItemClick={this.onItemClick}
                          onItemSelected={this.onDirentSelected}
                          onItemDelete={this.onMainPanelItemDelete}
                          onItemRename={this.onMainPanelItemRename}
                          deleteFilesCallback={this.deleteItemsAjaxCallback}
                          renameFileCallback={this.renameItemAjaxCallback}
                          onItemMove={this.onMoveItem}
                          moveFileCallback={this.moveItemsAjaxCallback}
                          copyFileCallback={this.copyItemsAjaxCallback}
                          convertFileCallback={this.convertFileAjaxCallback}
                          onItemConvert={this.onConvertItem}
                          onDirentClick={this.onDirentClick}
                          updateDirent={this.updateDirent}
                          updateDirentMetadata={this.updateDirentMetadata}
                          isAllItemSelected={this.state.isAllDirentSelected}
                          onAllItemSelected={this.onAllDirentSelected}
                          selectedDirentList={this.state.selectedDirentList}
                          onSelectedDirentListUpdate={this.onSelectedDirentListUpdate}
                          onItemsMove={this.onMoveItems}
                          onItemsDelete={this.onDeleteItems}
                          onFileTagChanged={this.onFileTagChanged}
                          showDirentDetail={this.showDirentDetail}
                          eventBus={this.props.eventBus}
                          updateCurrentDirent={this.updateCurrentDirent}
                          updateDetailDirent={this.updateDetailDirent}
                          updateCurrentPath={this.updatePath}
                          toggleShowDirentToolbar={this.toggleShowDirentToolbar}
                          updateTreeNode={this.updateTreeNode}
                          sortTreeNode={this.sortTreeNode}
                          columns={this.state.currentMode === TABLE_MODE ? this.state.tableViewColumns : this.state.columns}
                          hiddenColumnKeys={this.state.currentMode === TABLE_MODE ? this.state.hiddenTableViewColumnKeys : this.state.hiddenColumnKeys}
                          onColumnOrderChange={this.onTableViewColumnOrder}
                          rowHeight={rowHeight}
                          onUploadFile={this.onUploadFile}
                          onUploadFolder={this.onUploadFolder}
                          loadDirentList={this.loadDirentList}
                        />
                        :
                        <div className="message err-tip">{gettext('Folder does not exist.')}</div>
                      }
                      {!isCustomPermission && this.state.isDirentDetailShow && currentMode !== CHAT_MODE && (
                        <Detail
                          path={detailPath}
                          repoID={this.props.repoID}
                          currentRepoInfo={{ ...this.state.currentRepoInfo }}
                          dirent={renderedDetailDirent}
                          selectedDirents={this.state.selectedDirentList}
                          repoTags={this.state.repoTags}
                          fileTags={this.state.isViewFile ? this.state.fileTags : []}
                          onFileTagChanged={this.onFileTagChanged}
                          onClose={this.closeDirentDetail}
                          currentMode={this.state.currentMode}
                        />
                      )}
                    </div>
                  </div>
                  {canUpload && this.state.pathExist && !this.state.isViewFile && ![METADATA_MODE, TAGS_MODE, HISTORY_MODE, TRASH_MODE, SETTINGS_MODE, CHAT_MODE].includes(this.state.currentMode) && (
                    <FileUploader
                      ref={uploader => this.uploader = uploader}
                      dragAndDrop={true}
                      path={this.state.path}
                      repoID={this.props.repoID}
                      direntList={this.state.direntList}
                      onFileUploadSuccess={this.onFileUploadSuccess}
                      isCustomPermission={isCustomPermission}
                    />
                  )}
                </div>
                {isCopyMoveProgressDialogShow && (
                  <CopyMoveDirentProgressDialog
                    type={this.state.asyncOperationType}
                    asyncOperatedFilesLength={this.state.asyncOperatedFilesLength}
                    asyncOperationProgress={this.state.asyncOperationProgress}
                    toggleDialog={this.onMoveProgressDialogToggle}
                  />
                )}
                {isDeleteFolderDialogOpen && (
                  <DeleteFolderDialog
                    repoID={this.props.repoID}
                    path={this.state.folderToDelete}
                    deleteFolder={this.deleteFolder}
                    toggleDialog={this.toggleDeleteFolderDialog}
                  />
                )}
                <MediaQuery query="(max-width: 767.8px)">
                  <Modal zIndex="1030" isOpen={!isDesktop && this.state.isTreePanelShown} toggle={this.toggleTreePanel} contentClassName="d-none"></Modal>
                </MediaQuery>
              </MetadataProvider>
            </MetadataMiddlewareProvider>
          </MetadataStatusProvider>
        </DndProvider>
      </FileOperationsProvider>
    );
  }
}

LibContentView.propTypes = propTypes;

export default LibContentView;
