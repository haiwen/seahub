import React from 'react';
import PropTypes from 'prop-types';
import SortOptionsDialog from '@/components/dialog/sort-options';
import Icon from '@/components/icon';
import {
  SETTINGS_MODE,
  TRASH_MODE
} from '@/constants/view-mode';
import DirPath from './dir-path';
import withDynamicPathWidth from './withDynamicPathWidth';

// Wrap DirPath with dynamic width HOC (without extra wrapper)
const DirPathWithDynamicWidth = withDynamicPathWidth(DirPath);

DirPathWithDynamicWidth.displayName = 'DirPathWithDynamicWidth';

const propTypes = {
  currentMode: PropTypes.string.isRequired,
  currentRepoInfo: PropTypes.object.isRequired,
  repoID: PropTypes.string.isRequired,
  repoName: PropTypes.string.isRequired,
  userPerm: PropTypes.string,
  currentPath: PropTypes.string.isRequired,
  onPathClick: PropTypes.func.isRequired,
  onTabNavClick: PropTypes.func,
  pathPrefix: PropTypes.array,
  fileTags: PropTypes.array.isRequired,
  toggleTreePanel: PropTypes.func.isRequired,
  isTreePanelShown: PropTypes.bool.isRequired,
  direntList: PropTypes.array,
  sortBy: PropTypes.string,
  sortOrder: PropTypes.string,
  sortItems: PropTypes.func,
  repoEncrypted: PropTypes.bool.isRequired,
  isGroupOwnedRepo: PropTypes.bool.isRequired,
  enableDirPrivateShare: PropTypes.bool.isRequired,
  showShareBtn: PropTypes.bool.isRequired,
  onUploadFile: PropTypes.func.isRequired,
  onUploadFolder: PropTypes.func.isRequired,
  onDeleteFolder: PropTypes.func,
  fullDirentList: PropTypes.array.isRequired,
  filePermission: PropTypes.string,
  repoTags: PropTypes.array.isRequired,
  onFileTagChanged: PropTypes.func.isRequired,
  onItemMove: PropTypes.func.isRequired,
  loadDirentList: PropTypes.func.isRequired,
};

class CurDirPath extends React.Component {

  constructor(props) {
    super(props);
    this.state = {
      isSortOptionsDialogOpen: false
    };
  }

  toggleSortOptionsDialog = () => {
    this.setState({
      isSortOptionsDialogOpen: !this.state.isSortOptionsDialogOpen
    });
  };

  render() {
    const { currentMode } = this.props;
    return (
      <div className="cur-dir-path d-flex justify-content-between align-items-center">
        <DirPathWithDynamicWidth
          currentRepoInfo={this.props.currentRepoInfo}
          repoID={this.props.repoID}
          repoName={this.props.repoName}
          repoEncrypted={this.props.repoEncrypted}
          isGroupOwnedRepo={this.props.isGroupOwnedRepo}
          pathPrefix={this.props.pathPrefix}
          currentPath={this.props.currentPath}
          userPerm={this.props.userPerm}
          onPathClick={this.props.onPathClick}
          onTrashPathClick={this.props.onTrashPathClick}
          onTabNavClick={this.props.onTabNavClick}
          fileTags={this.props.fileTags}
          toggleTreePanel={this.props.toggleTreePanel}
          isTreePanelShown={this.props.isTreePanelShown}
          enableDirPrivateShare={this.props.enableDirPrivateShare}
          showShareBtn={this.props.showShareBtn}
          onUploadFile={this.props.onUploadFile}
          onUploadFolder={this.props.onUploadFolder}
          onDeleteFolder={this.props.onDeleteFolder}
          direntList={this.props.fullDirentList}
          filePermission={this.props.filePermission}
          onFileTagChanged={this.props.onFileTagChanged}
          repoTags={this.props.repoTags}
          eventBus={this.props.eventBus}
          onItemMove={this.props.onItemMove}
          loadDirentList={this.props.loadDirentList}
        />
        {!this.props.isDesktop &&
          this.props.direntList.length > 0 &&
          ![SETTINGS_MODE, TRASH_MODE].includes(currentMode) && (
          <span className="action-icon d-flex align-items-center" onClick={this.toggleSortOptionsDialog}>
            <Icon symbol="sort" aria-hidden="true" />
          </span>
        )}
        {this.state.isSortOptionsDialogOpen &&
          <SortOptionsDialog
            toggleDialog={this.toggleSortOptionsDialog}
            sortBy={this.props.sortBy}
            sortOrder={this.props.sortOrder}
            sortItems={this.props.sortItems}
          />
        }
      </div>
    );
  }
}

CurDirPath.propTypes = propTypes;

export default CurDirPath;
