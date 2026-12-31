import React from 'react';
import { navigate } from '@gatsbyjs/reach-router';
import PropTypes from 'prop-types';
import { createRoot } from 'react-dom/client';
import { bloxbergAPI } from '@/api/bloxberg-api';
import Loading from '@/components/loading';
import CommonToolbar from '@/components/toolbar/common-toolbar';
import {
  gettext,
  siteRoot,
  mediaUrl,
  logoPath,
  logoWidth,
  logoHeight,
  siteTitle,
} from '@/utils/constants';
import { Utils } from '@/utils/utils';

import '@/css/toolbar.css';
import '@/css/search.css';
import '@/css/repo-snapshot.css';

const {
  certObjId,
  repoName,
  transactionId,
  explorerUrl,
  hasCommit,
  commitTime,
  commitDesc,
  commitRelativeTime,
  showAuthor,
  authorAvatarURL,
  authorName,
  authorNickName,
  certifiedAt,
  certifiedBy,
} = window.app.pageOptions;

class BloxbergRepoSnapshot extends React.Component {

  constructor(props) {
    super(props);
    this.state = {
      isLoading: true,
      errorMsg: '',
      folderPath: '/',
      folderItems: [],
    };
  }

  componentDidMount() {
    this.renderFolder(this.state.folderPath);
  }

  onSearchedClick = (selectedItem) => {
    if (selectedItem.is_dir === true) {
      const url = siteRoot + 'library/' + selectedItem.repo_id + '/' + selectedItem.repo_name + selectedItem.path;
      navigate(url, { replace: true });
    } else {
      const url = siteRoot + 'lib/' + selectedItem.repo_id + '/file' + Utils.encodePath(selectedItem.path);
      const newWindow = window.open('about:blank');
      if (newWindow) {
        newWindow.location.href = url;
      }
    }
  };

  renderFolder = (folderPath) => {
    this.setState({
      folderPath,
      folderItems: [],
      errorMsg: '',
      isLoading: true,
    });

    bloxbergAPI.listSnapshotDir(certObjId, folderPath).then((res) => {
      this.setState({
        isLoading: false,
        folderItems: (res.data && res.data.dirent_list) || [],
      });
    }).catch((error) => {
      this.setState({
        isLoading: false,
        errorMsg: Utils.getErrorMsg(error, true),
      });
    });
  };

  clickFolderPath = (folderPath, e) => {
    e.preventDefault();
    this.renderFolder(folderPath);
  };

  renderPath = () => {
    const path = this.state.folderPath;
    const pathList = path.split('/');

    if (path === '/') {
      return <span className="text-truncate" title={repoName}>{repoName}</span>;
    }

    return (
      <React.Fragment>
        <a href="#" onClick={this.clickFolderPath.bind(this, '/')} className="text-truncate" title={repoName}>{repoName}</a>
        <span className="mx-1">/</span>
        {pathList.map((item, index) => {
          if (index > 0 && index !== pathList.length - 1) {
            return (
              <React.Fragment key={index}>
                <a href="#" onClick={this.clickFolderPath.bind(this, pathList.slice(0, index + 1).join('/'))} className="text-truncate" title={pathList[index]}>
                  {pathList[index]}
                </a>
                <span className="mx-1">/</span>
              </React.Fragment>
            );
          }
          return null;
        })}
        <span className="text-truncate" title={pathList[pathList.length - 1]}>{pathList[pathList.length - 1]}</span>
      </React.Fragment>
    );
  };

  render() {
    const { folderPath } = this.state;

    return (
      <div className="h-100 d-flex flex-column">
        <div className="top-header d-flex justify-content-between">
          <a href={siteRoot}>
            <img src={mediaUrl + logoPath} height={logoHeight} width={logoWidth} title={siteTitle} alt="logo" />
          </a>
          <CommonToolbar onSearchedClick={this.onSearchedClick} />
        </div>
        <div className="flex-auto container-fluid pt-4 pb-6 o-auto">
          <div className="row">
            <div className="col-md-10 offset-md-1">
              <div className="d-flex align-items-center justify-content-between flex-wrap mb-2">
                <h2 className="m-0">
                  <span>{repoName}</span>
                  {hasCommit && commitTime && (
                    <React.Fragment>
                      {' '}
                      <span className="heading-commit-time">({commitTime})</span>
                    </React.Fragment>
                  )}
                </h2>
                <span
                  style={{
                    display: 'inline-block',
                    padding: '4px 10px',
                    borderRadius: '12px',
                    backgroundColor: '#e6f4ea',
                    color: '#137333',
                    fontSize: '12px',
                    fontWeight: 600,
                  }}
                >
                  {gettext('bloxberg Certified Snapshot')}
                </span>
              </div>

              {transactionId && (
                <div className="mb-2 small text-secondary">
                  <strong>{gettext('Transaction ID')}: </strong>
                  {explorerUrl ? (
                    <a href={explorerUrl} target="_blank" rel="noopener noreferrer" className="text-monospace">
                      {transactionId}
                    </a>
                  ) : (
                    <span className="text-monospace">{transactionId}</span>
                  )}
                </div>
              )}

              {folderPath === '/' && (
                hasCommit ? (
                  <div className="d-flex mb-2 align-items-center">
                    <p className="m-0">{commitDesc}</p>
                    <div className="ml-4 border-left pl-4 d-flex align-items-center">
                      {showAuthor ? (
                        <React.Fragment>
                          <img src={authorAvatarURL} width="20" height="20" alt="" className="rounded mr-1" />
                          <a href={`${siteRoot}profile/${encodeURIComponent(authorName)}/`}>{authorNickName}</a>
                        </React.Fragment>
                      ) : (
                        <span>{gettext('Unknown')}</span>
                      )}
                      <p className="m-0 ml-2" dangerouslySetInnerHTML={{ __html: commitRelativeTime }}></p>
                    </div>
                  </div>
                ) : (
                  <div className="mb-2 small text-secondary">
                    <span>{gettext('Original commit history is no longer available.')}</span>
                    {certifiedAt && (
                      <span className="ml-2">
                        {gettext('Requested at')}: {certifiedAt}
                      </span>
                    )}
                    {certifiedBy && (
                      <span className="ml-2">
                        {gettext('Requested by')}: {certifiedBy}
                      </span>
                    )}
                  </div>
                )
              )}

              <div className="d-flex justify-content-between align-items-center op-bar">
                <p className="m-0">{gettext('Current path: ')}{this.renderPath()}</p>
              </div>
              <SnapshotContent
                data={this.state}
                renderFolder={this.renderFolder}
              />
            </div>
          </div>
        </div>
      </div>
    );
  }
}

class SnapshotContent extends React.Component {

  constructor(props) {
    super(props);
    this.theadData = [
      { width: '5%', text: '' },
      { width: '43%', text: gettext('Name') },
      { width: '12%', text: gettext('Size') },
      { width: '14%', text: '' },
      { width: '14%', text: '' },
      { width: '12%', text: '' },
    ];
  }

  render() {
    const { isLoading, errorMsg, folderPath, folderItems } = this.props.data;

    if (isLoading) {
      return <Loading />;
    }

    if (errorMsg) {
      return <p className="error mt-6 text-center">{errorMsg}</p>;
    }

    return (
      <table className="table-hover">
        <thead>
          <tr>
            {this.theadData.map((item, index) => (
              <th key={index} width={item.width}>{item.text}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {folderItems.map((item, index) => (
            <SnapshotFolderItem
              key={item.path || index}
              item={item}
              folderPath={folderPath}
              renderFolder={this.props.renderFolder}
            />
          ))}
        </tbody>
      </table>
    );
  }
}

SnapshotContent.propTypes = {
  data: PropTypes.object.isRequired,
  renderFolder: PropTypes.func.isRequired,
};

class SnapshotFolderItem extends React.Component {

  constructor(props) {
    super(props);
    this.state = {
      isIconShown: false,
    };
  }

  handleMouseOver = () => {
    this.setState({ isIconShown: true });
  };

  handleMouseOut = () => {
    this.setState({ isIconShown: false });
  };

  renderFolder = (e) => {
    e.preventDefault();
    const { item, folderPath } = this.props;
    this.props.renderFolder(item.path || Utils.joinPath(folderPath, item.name));
  };

  render() {
    const { item } = this.props;
    const { isIconShown } = this.state;

    if (item.type === 'dir') {
      return (
        <tr onMouseOver={this.handleMouseOver} onMouseOut={this.handleMouseOut}>
          <td className="text-center">
            <img src={Utils.getFolderIconUrl()} alt={gettext('Directory')} width="24" />
          </td>
          <td>
            <a href="#" onClick={this.renderFolder}>{item.name}</a>
          </td>
          <td></td>
          <td></td>
          <td></td>
          <td></td>
        </tr>
      );
    }

    const certPageUrl = item.cert_url || '';
    const pdfDownloadUrl = item.pdf_url ? `${item.pdf_url}${item.pdf_url.includes('?') ? '&' : '?'}dl=1` : '';
    const fileDownloadUrl = item.file_url || '';

    return (
      <tr onMouseOver={this.handleMouseOver} onMouseOut={this.handleMouseOut}>
        <td className="text-center">
          <img src={Utils.getFileIconUrl(item.name)} alt={gettext('File')} width="24" />
        </td>
        <td>
          {certPageUrl ? (
            <a href={certPageUrl} target="_blank" rel="noopener noreferrer">
              {item.name}
            </a>
          ) : (
            <span>{item.name}</span>
          )}
        </td>
        <td>{typeof item.size === 'number' ? Utils.bytesToSize(item.size) : ''}</td>
        <td className="text-center">
          {certPageUrl && (
            <a
              href={certPageUrl}
              target="_blank"
              rel="noopener noreferrer"
              className={isIconShown ? '' : 'invisible'}
            >
              {gettext('Verify Certificate')}
            </a>
          )}
        </td>
        <td className="text-center">
          {pdfDownloadUrl && (
            <a
              href={pdfDownloadUrl}
              download
              className={isIconShown ? '' : 'invisible'}
            >
              {gettext('Download Certificate')}
            </a>
          )}
        </td>
        <td className="text-center">
          {fileDownloadUrl && (
            <a
              href={fileDownloadUrl}
              className={isIconShown ? '' : 'invisible'}
            >
              {gettext('Download File')}
            </a>
          )}
        </td>
      </tr>
    );
  }
}

SnapshotFolderItem.propTypes = {
  item: PropTypes.object.isRequired,
  folderPath: PropTypes.string.isRequired,
  renderFolder: PropTypes.func.isRequired,
};

const root = createRoot(document.getElementById('wrapper'));
root.render(<BloxbergRepoSnapshot />);
