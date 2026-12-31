import React from 'react';
import Cookies from 'js-cookie';
import PropTypes from 'prop-types';
import imageAPI from '@/api/image-api';
import { seafileAPI } from '@/api/seafile-api';
import ImageDialog from '@/components/dialog/image-dialog';
import CustomDropdown from '@/components/dropdown';
import ModalPortal from '@/components/modal-portal';
import toaster from '@/components/toast';
import TreeView from '@/components/tree-view/tree-view';
import { EVENT_BUS_TYPE } from '@/constants/event-bus-type';
import { fileServerRoot, gettext, siteRoot, thumbnailSizeForOriginal, thumbnailDefaultSize, SF_DIRECTORY_TREE_SORT_BY_KEY, SF_DIRECTORY_TREE_SORT_ORDER_KEY } from '@/utils/constants';
import TextTranslation from '@/utils/text-translation';
import { updateImageThumbnail, Utils } from '@/utils/utils';
import TreeSection from './tree-section';

const propTypes = {
  repoID: PropTypes.string.isRequired,
  currentPath: PropTypes.string.isRequired,
  treeData: PropTypes.object.isRequired,
  userPerm: PropTypes.string.isRequired,
  currentRepoInfo: PropTypes.object.isRequired,
  direntList: PropTypes.array,
  currentNode: PropTypes.object,
  eventBus: PropTypes.object,
  getMenuContainerSize: PropTypes.func,
  onNodeClick: PropTypes.func.isRequired,
  onNodeCollapse: PropTypes.func.isRequired,
  onNodeExpanded: PropTypes.func.isRequired,
  onRenameNode: PropTypes.func.isRequired,
  onDeleteNode: PropTypes.func.isRequired,
  onItemMove: PropTypes.func.isRequired,
  onItemsMove: PropTypes.func.isRequired,
  updateDirent: PropTypes.func,
  sortTreeNode: PropTypes.func,
};

const SORT_KEY_MAP = {
  'name-asc': TextTranslation.ASCENDING_BY_NAME.key,
  'name-desc': TextTranslation.DESCENDING_BY_NAME.key,
};

class DirFiles extends React.Component {

  constructor(props) {
    super(props);
    this.state = {
      opNode: null,
      isAddFileDialogShow: false,
      isAddFolderDialogShow: false,
      isNodeImagePopupOpen: false,
      imageNodeItems: [],
      imageIndex: 0,
      operationList: [],
      isDisplayFiles: localStorage.getItem('sf_display_files') === 'true' || false,
      sortKey: TextTranslation.ASCENDING_BY_NAME.key,
    };
    this.isNodeMenuShow = true;
    this.imageItemsSnapshot = [];
    this.imageIndexSnapshot = 0;
    this.createRequestId = 0;
  }

  componentDidMount() {
    const sortBy = Cookies.get(SF_DIRECTORY_TREE_SORT_BY_KEY) || 'name';
    const sortOrder = Cookies.get(SF_DIRECTORY_TREE_SORT_ORDER_KEY) || 'asc';
    const sortKey = SORT_KEY_MAP[`${sortBy}-${sortOrder}`];
    this.setState({ sortKey });

    const invalidate = () => { this.createRequestId += 1; };
    this.unsubscribers = [
      this.props.eventBus?.subscribe(EVENT_BUS_TYPE.CREATE_FOLDER, invalidate),
      this.props.eventBus?.subscribe(EVENT_BUS_TYPE.CREATE_FILE, invalidate),
    ];
  }

  componentWillUnmount() {
    this.createRequestId += 1;
    this.unsubscribers?.forEach(fn => fn && fn());
  }

  componentDidUpdate(prevProps) {
    if (prevProps.direntList.length < this.props.direntList.length && this.state.isNodeImagePopupOpen) {
      if (this.state.imageNodeItems.length === 0) {
        this.setState({
          isNodeImagePopupOpen: false,
        });
      } else {
        this.setState({
          imageNodeItems: this.imageItemsSnapshot,
          imageIndex: this.imageIndexSnapshot,
        });
      }
    }
  }

  UNSAFE_componentWillReceiveProps(nextProps) {
    this.setState({ opNode: nextProps.currentNode });
  }

  getMenuList = () => {
    const { userPerm } = this.props;
    const { sortKey } = this.state;
    const list = [];
    if (userPerm == 'rw') {
      list.push(
        { ...TextTranslation.NEW_FOLDER, onClick: () => this.onMoreOperationClick(TextTranslation.NEW_FOLDER.key) },
        { ...TextTranslation.NEW_FILE, onClick: () => this.onMoreOperationClick(TextTranslation.NEW_FILE.key) }
      );
    }
    list.push({ ...TextTranslation.DISPLAY_FILES, checked: this.state.isDisplayFiles, onClick: () => this.onMoreOperationClick(TextTranslation.DISPLAY_FILES.key) });
    list.push('Divider');
    list.push({ ...TextTranslation.ASCENDING_BY_NAME, checked: sortKey === TextTranslation.ASCENDING_BY_NAME.key, onClick: () => this.onMoreOperationClick(TextTranslation.ASCENDING_BY_NAME.key) });
    list.push({ ...TextTranslation.DESCENDING_BY_NAME, checked: sortKey === TextTranslation.DESCENDING_BY_NAME.key, onClick: () => this.onMoreOperationClick(TextTranslation.DESCENDING_BY_NAME.key) });
    return list;
  };

  onNodeClick = (node) => {
    this.setState({ opNode: node });
    if (Utils.imageCheck(node?.object?.name || '')) {
      this.showNodeImagePopup(node);
      return;
    }
    this.props.onNodeClick(node);
  };

  onMoreOperationClick = (operation) => {
    this.onMenuItemClick(operation);
  };

  dispatchCreateOperation = (eventType, node) => {
    const { eventBus, repoID, treeData } = this.props;
    const validNode = node || treeData.root;
    if (!validNode) {
      return;
    }
    const requestId = ++this.createRequestId;
    if (validNode.isLoaded) {
      const children = validNode.children.map(item => item.object);
      eventBus.dispatch(eventType, validNode.path, children);
      return;
    }
    seafileAPI.listDir(repoID, validNode.path).then((res) => {
      if (requestId !== this.createRequestId) {
        return;
      }
      const children = res.data?.dirent_list || [];
      eventBus.dispatch(eventType, validNode.path, children);
    }).catch((error) => {
      if (requestId !== this.createRequestId) {
        return;
      }
      this.handleError(error);
    });
  };

  onMenuItemClick = (operation, node) => {
    const { eventBus, onRenameNode } = this.props;
    this.setState({ opNode: node });
    switch (operation) {
      case 'New Folder': {
        this.dispatchCreateOperation(EVENT_BUS_TYPE.CREATE_FOLDER, node);
        break;
      }
      case 'New File': {
        this.dispatchCreateOperation(EVENT_BUS_TYPE.CREATE_FILE, node);
        break;
      }
      case 'Rename': {
        const parentNode = node.parentNode ? node.parentNode : node;
        const children = parentNode.children.map(item => item.object);
        eventBus.dispatch(EVENT_BUS_TYPE.RENAME_FILE, node.object, children, (newName) => onRenameNode(node, newName));
        break;
      }
      case 'Delete':
        this.onDeleteNode(node);
        break;
      case 'Copy': {
        const path = node.parentNode.path;
        const dirent = node.object;
        eventBus.dispatch(EVENT_BUS_TYPE.COPY_FILE, path, dirent, false);
        break;
      }
      case 'Move': {
        const path = node.parentNode.path;
        const dirent = node.object;
        eventBus.dispatch(EVENT_BUS_TYPE.MOVE_FILE, path, dirent, false);
        break;
      }
      case 'Open in New Tab':
        this.onOpenFile(node);
        break;
      case 'Display files':
        this.onDisplayFilesToggle();
        break;
      case 'Ascending by name': {
        this.props.sortTreeNode('name', 'asc');
        this.setState({ sortKey: TextTranslation.ASCENDING_BY_NAME.key });
        break;
      }
      case 'Descending by name': {
        this.props.sortTreeNode('name', 'desc');
        this.setState({ sortKey: TextTranslation.DESCENDING_BY_NAME.key });
        break;
      }
    }
  };

  onDeleteNode = (node) => {
    this.props.onDeleteNode(node);
  };

  onOpenFile = (node) => {
    let newUrl = siteRoot + 'lib/' + this.props.repoID + '/file' + Utils.encodePath(node.path);
    window.open(newUrl, '_blank');
  };

  onDisplayFilesToggle = () => {
    this.setState({ isDisplayFiles: !this.state.isDisplayFiles }, () => {
      localStorage.setItem('sf_display_files', this.state.isDisplayFiles);
    });
  };

  checkDuplicatedName = (newName) => {
    let node = this.state.opNode;
    // root node to new node conditions: parentNode is null,
    let parentNode = node.parentNode ? node.parentNode : node;
    let childrenObject = parentNode.children.map(item => {
      return item.object;
    });
    let isDuplicated = childrenObject.some(object => {
      return object.name === newName;
    });
    return isDuplicated;
  };

  showNodeImagePopup = (node) => {
    let childrenNode = node.parentNode.children;
    let items = childrenNode.filter((item) => {
      return Utils.imageCheck(item.object.name);
    });
    let imageNames = items.map((item) => {
      return item.object.name;
    });
    this.setState({
      isNodeImagePopupOpen: true,
      imageNodeItems: this.prepareImageItems(node),
      imageIndex: imageNames.indexOf(node.object.name)
    });
  };

  prepareImageItems = (node) => {
    let childrenNode = node.parentNode.children;
    let items = childrenNode.filter((item) => {
      return Utils.imageCheck(item.object.name);
    });

    const repoEncrypted = this.props.currentRepoInfo.encrypted;
    const repoID = this.props.repoID;
    let prepareItem = (item) => {
      const { name, mtime, id } = item.object;
      const path = Utils.encodePath(Utils.joinPath(node.parentNode.path, name));
      const fileExt = name.substr(name.lastIndexOf('.') + 1).toLowerCase();
      const isGIF = fileExt === 'gif';
      const src = `${siteRoot}repo/${repoID}/raw${path}`;
      let thumbnail = '';
      if (repoEncrypted || isGIF) {
        thumbnail = src;
      } else {
        thumbnail = `${siteRoot}thumbnail/${repoID}/${thumbnailSizeForOriginal}${path}?mtime=${mtime}`;
      }
      return {
        id,
        name,
        parentDir: node.parentNode.path,
        src,
        thumbnail,
        'url': `${siteRoot}lib/${repoID}/file${path}`,
        'node': items.find(item => item.path.split('/').pop() === name),
        'downloadURL': `${fileServerRoot}repos/${repoID}/files${path}/?op=download`,
      };
    };

    return items.map((item) => { return prepareItem(item); });
  };

  closeNodeImagePopup = () => {
    this.setState({
      isNodeImagePopupOpen: false
    });
  };

  moveToPrevImage = () => {
    const imageItemsLength = this.state.imageNodeItems.length;
    this.setState((prevState) => ({
      imageIndex: (prevState.imageIndex + imageItemsLength - 1) % imageItemsLength
    }));
  };

  moveToNextImage = () => {
    const imageItemsLength = this.state.imageNodeItems.length;
    this.setState((prevState) => ({
      imageIndex: (prevState.imageIndex + 1) % imageItemsLength
    }));
  };

  deleteImage = () => {
    this.imageItemsSnapshot = this.state.imageNodeItems;
    this.imageIndexSnapshot = this.state.imageIndex;

    if (this.state.imageNodeItems.length > this.state.imageIndex) {
      this.props.onDeleteNode(this.state.imageNodeItems[this.state.imageIndex].node);
    }
    const imageNodeItems = this.state.imageNodeItems.filter((item, index) => index !== this.state.imageIndex);

    if (!imageNodeItems.length) {
      this.setState({
        isNodeImagePopupOpen: false,
        imageNodeItems: [],
        imageIndex: 0
      });
    } else {
      this.setState((prevState) => ({
        imageNodeItems: imageNodeItems,
        imageIndex: (prevState.imageIndex + 1) % imageNodeItems.length,
      }));
    }
  };

  handleError = (error) => {
    toaster.danger(Utils.getErrorMsg(error));
  };

  rotateImage = (imageIndex, angle) => {
    if (imageIndex >= 0 && angle !== 0) {
      let { repoID } = this.props;
      let imageName = this.state.imageNodeItems[imageIndex].name;
      let path = this.state.opNode.path;
      imageAPI.rotateImage(repoID, path, 360 - angle).then((res) => {
        seafileAPI.createThumbnail(repoID, path, thumbnailDefaultSize).then((res) => {
          // Generate a unique query parameter to bust the cache
          const cacheBuster = new Date().getTime();
          const newThumbnailSrc = `${res.data.encoded_thumbnail_src}?t=${cacheBuster}`;

          // Update correct image thumbnail into lightbox component
          const adjustedThumbnailSrc = updateImageThumbnail(newThumbnailSrc);
          this.setState((prevState) => {
            const updatedImageItems = [...prevState.imageNodeItems];
            updatedImageItems[imageIndex].thumbnail = adjustedThumbnailSrc;
            return { imageNodeItems: updatedImageItems };
          });
          // Update the thumbnail URL with the cache-busting query parameter
          const item = this.props.direntList.find((item) => item.name === imageName);
          this.props.updateDirent(item, { encoded_thumbnail_src: newThumbnailSrc, mtime: cacheBuster });
          this.props.updateTreeNode(path, ['encoded_thumbnail_src', 'mtime'], [newThumbnailSrc, cacheBuster]);
        }).catch(error => {
          this.handleError(error);
        });
      }).catch(error => {
        this.handleError(error);
      });
    }
  };

  renderTreeSectionHeaderOperations = (props) => {
    const moreOperation = (
      <div className="tree-section-header-operation tree-section-more-operation" key='tree-section-more-operation'>
        <CustomDropdown
          {...props}
          variant='control'
          items={this.getMenuList()}
        />
      </div>
    );
    return [moreOperation];
  };

  setImageIndex = (index) => {
    this.setState({ imageIndex: index });
  };

  hasWritePermission = (userPerm) => {
    if (userPerm === 'rw') return true;
    const { isCustomPermission, customPermission } = Utils.getUserPermission(userPerm);
    return Boolean(isCustomPermission && customPermission.permission.modify);
  };

  canDropToRoot = () => {
    return this.hasWritePermission(this.props.currentRepoInfo?.permission);
  };

  isInternalDirentDrag = (e) => {
    if (Utils.isIEBrowser()) return false;
    return Array.from(e.dataTransfer?.types || []).includes('application/drag-item-info');
  };

  canMoveDraggedItems = (items) => {
    const parentPath = items[0]?.nodeParentPath;
    if (!parentPath || parentPath === '/') return false;
    const parentPerm = parentPath === this.props.currentPath
      ? this.props.userPerm
      : this.props.treeData?.getNodeByPath?.(parentPath)?.object?.permission;
    if (parentPerm && !this.hasWritePermission(parentPerm)) return false;
    return items.every(({ nodeDirent }) => !nodeDirent?.permission || this.hasWritePermission(nodeDirent.permission));
  };

  onHeaderDrop = (e) => {
    if (Utils.isIEBrowser() || !this.canDropToRoot() || e.dataTransfer.files.length) return;
    const rawData = e.dataTransfer.getData('application/drag-item-info');
    if (!rawData) return;
    const dragStartNodeData = JSON.parse(rawData);
    if (Array.isArray(dragStartNodeData)) {
      if (!dragStartNodeData.length || !this.canMoveDraggedItems(dragStartNodeData)) return;
      this.props.onItemsMove(this.props.currentRepoInfo, '/');
      return;
    }
    if (!this.canMoveDraggedItems([dragStartNodeData])) return;
    const { nodeDirent, nodeParentPath } = dragStartNodeData;
    this.props.onItemMove(this.props.currentRepoInfo, nodeDirent, '/', nodeParentPath);
  };

  render() {
    const { repoID, currentRepoInfo, userPerm } = this.props;
    const { isCustomPermission, customPermission } = Utils.getUserPermission(userPerm);
    const currentImagePermission = this.state.imageNodeItems[this.state.imageIndex]?.node?.object?.permission || '';
    const { isCustomPermission: isImageCustomPermission, customPermission: imageCustomPermission } = Utils.getUserPermission(currentImagePermission);
    const canDeleteImage = ['rw', 'cloud-edit'].indexOf(currentImagePermission) !== -1 ||
      (isImageCustomPermission && imageCustomPermission.permission.delete);
    let canModifyFile = false;
    if (['rw', 'cloud-edit'].indexOf(userPerm) != -1) {
      canModifyFile = true;
    } else {
      if (isCustomPermission) {
        const { modify } = customPermission.permission;
        canModifyFile = modify;
      }
    }

    return (
      <>
        <TreeSection
          repoID={repoID}
          stateStorageKey="files"
          title={gettext('Files')}
          renderHeaderOperations={this.renderTreeSectionHeaderOperations}
          isHeaderDropAllowed={this.isInternalDirentDrag}
          onHeaderDrop={this.canDropToRoot() ? this.onHeaderDrop : undefined}
        >
          <TreeView
            repoID={repoID}
            userPerm={this.props.userPerm}
            treeData={this.props.treeData}
            currentPath={this.props.currentPath}
            currentRepoInfo={currentRepoInfo}
            isDisplayFiles={this.state.isDisplayFiles}
            isNodeMenuShow={this.isNodeMenuShow}
            onNodeClick={this.onNodeClick}
            onMenuItemClick={this.onMenuItemClick}
            getMenuContainerSize={this.props.getMenuContainerSize}
            onNodeExpanded={this.props.onNodeExpanded}
            onNodeCollapse={this.props.onNodeCollapse}
            onItemMove={this.props.onItemMove}
            onItemsMove={this.props.onItemsMove}
          />
        </TreeSection>
        {this.state.isNodeImagePopupOpen && (
          <ModalPortal>
            <ImageDialog
              repoID={repoID}
              repoInfo={currentRepoInfo}
              imageItems={this.state.imageNodeItems}
              imageIndex={this.state.imageIndex}
              setImageIndex={index => this.setImageIndex(index)}
              closeImagePopup={this.closeNodeImagePopup}
              moveToPrevImage={this.moveToPrevImage}
              moveToNextImage={this.moveToNextImage}
              onDeleteImage={canDeleteImage ? this.deleteImage : null}
              onRotateImage={this.rotateImage}
              enableRotate={canModifyFile}
              isCustomPermission={isCustomPermission}
            />
          </ModalPortal>
        )}
      </>
    );
  }
}

DirFiles.propTypes = propTypes;

export default DirFiles;
