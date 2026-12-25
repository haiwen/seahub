import React, { Component } from 'react';
import { Link } from '@gatsbyjs/reach-router';
import classnames from 'classnames';
import PropTypes from 'prop-types';
import { seafileAPI } from '@/api/seafile-api';
import { EVENT_BUS_TYPE } from '@/constants/event-bus-type';
import { gettext, siteRoot, isPro, username } from '@/utils/constants';
import EventBus from '@/utils/event-bus';
import { Utils } from '@/utils/utils';
import EmptyTip from '../../../components/empty-tip';
import SharePermissionEditor from '../../../components/select-editor/share-permission-editor';
import toaster from '../../../components/toast';
import Loading from '../../loading';
import OpIcon from '../../op-icon';

const itemPropTypes = {
  item: PropTypes.object.isRequired,
  deleteItem: PropTypes.func.isRequired,
  isRepoOwner: PropTypes.bool.isRequired
};

class Item extends Component {

  constructor(props) {
    super(props);
    this.state = {
      permission: this.props.item.permission,
      isHighlighted: false,
      isOperationShow: false,
    };
    this.permissions = ['rw', 'r'];
    if (isPro) {
      if (this.props.item.path === '/' && this.props.isRepoOwner) {
        this.permissions.push('admin');
      }
      this.permissions.push('cloud-edit', 'preview');
    }
  }

  onMouseEnter = () => {
    this.setState({
      isHighlighted: true,
      isOperationShow: true
    });
  };

  onMouseLeave = () => {
    this.setState({
      isHighlighted: false,
      isOperationShow: false
    });
  };

  onDeleteLink = (e) => {
    e.preventDefault();
    this.props.deleteItem(this.props.item);
  };

  changePerm = (permission) => {
    const item = this.props.item;
    seafileAPI.updateShareToGroupItemPermission(item.repo_id, item.path, 'group', item.share_to, permission).then(() => {
      this.setState({
        permission: permission,
      });
    }).catch(error => {
      let errMessage = Utils.getErrorMsg(error);
      toaster.danger(errMessage);
    });
  };

  render() {
    const { isHighlighted } = this.state;

    let objUrl;
    let item = this.props.item;
    let path = item.path === '/' ? '/' : item.path.slice(0, item.path.length - 1);

    objUrl = `${siteRoot}library/${item.repo_id}/${encodeURIComponent(item.repo_name)}${Utils.encodePath(path)}`;

    return (
      <tr
        className={classnames({
          'tr-highlight': isHighlighted
        })}
        onMouseEnter={this.onMouseEnter}
        onMouseLeave={this.onMouseLeave}
        onFocus={this.onMouseEnter}
      >
        <td>
          <Link to={objUrl} title={item.path}>{Utils.getFolderName(item.path)}</Link>
          {item.path !== '/' && (
            <div className="text-secondary small text-truncate" title={item.path}>{item.path}</div>
          )}
        </td>
        <td className="name">{item.share_to_name}</td>
        <td className="text-truncate" title={item.creator_contact_email || item.creator_email || ''}>
          {item.creator_name || '--'}
        </td>
        <td>
          <SharePermissionEditor
            repoID={item.repo_id}
            isTextMode={true}
            autoFocus={true}
            isEditIconShow={this.state.isOperationShow}
            currentPermission={this.state.permission}
            permissions={this.permissions}
            onPermissionChanged={this.changePerm}
          />
        </td>
        <td>
          <OpIcon
            symbol="close"
            className={`op-icon ${this.state.isOperationShow ? '' : 'd-none'}`}
            op={this.onDeleteLink}
            title={gettext('Delete')}
          />
        </td>
      </tr>
    );
  }
}

Item.propTypes = itemPropTypes;

const propTypes = {
  repo: PropTypes.object.isRequired,
};

class RepoShareAdminGroupShares extends Component {

  constructor(props) {
    super(props);
    this.state = {
      loading: true,
      errorMsg: '',
      items: [],
    };
  }

  componentDidMount() {
    seafileAPI.getAllRepoFolderShareInfo(this.props.repo.repo_id, 'group').then((res) => {
      this.setState({
        loading: false,
        items: res.data.share_info_list,
      });
    }).catch((error) => {
      this.setState({
        loading: false,
        errorMsg: Utils.getErrorMsg(error, true) // true: show login tip if 403
      });
    });
  }

  deleteItem = (item) => {
    const eventBus = EventBus.getInstance();
    seafileAPI.deleteShareToGroupItem(item.repo_id, item.path, 'group', item.share_to).then(res => {
      if (item.path === '/') {
        eventBus.dispatch(EVENT_BUS_TYPE.UNSHARE_REPO_TO_GROUP, { repo_id: item.repo_id, group_id: item.share_to });
      }
      let items = this.state.items.filter(shareItem => {
        return shareItem.path + shareItem.share_to !== item.path + item.share_to;
      });
      this.setState({ items: items });
      let message = gettext('Successfully deleted 1 item');
      toaster.success(message);
    }).catch((error) => {
      let errMessage = Utils.getErrorMsg(error);
      toaster.danger(errMessage);
    });
  };

  render() {
    const { loading, errorMsg, items } = this.state;
    const { repo } = this.props;
    const isRepoOwner = repo.owner_email === username;
    return (
      <div className="h-100 d-flex flex-column">
        <div className="d-flex justify-content-between align-items-center pb-2 mt-1 pr-1 border-bottom">
          <h6 className="font-weight-normal m-0">{gettext('Group Shares')}</h6>
        </div>
        <div className='flex-fill'>
          {loading
            ? <Loading />
            : errorMsg
              ? <p className="error text-center mt-8">{errorMsg}</p>
              : items.length == 0
                ? <EmptyTip text={gettext('No items')} size="sm" className="h-100 m-0" />
                :
                <table className="table-hover">
                  <thead>
                    <tr>
                      <th width="30%">{gettext('Name')}</th>
                      <th width="22%">{gettext('Group')}</th>
                      <th width="20%">{gettext('Creator')}</th>
                      <th width="20%">{gettext('Permission')}</th>
                      <th width="8%"></th>
                    </tr>
                  </thead>
                  <tbody>
                    {items.map(item => {
                      return (
                        <Item
                          key={`${item.path}-${item.share_to}`}
                          item={item}
                          deleteItem={this.deleteItem}
                          isRepoOwner={isRepoOwner}
                        />
                      );
                    })}
                  </tbody>
                </table>
          }
        </div>
      </div>
    );
  }
}

RepoShareAdminGroupShares.propTypes = propTypes;

export default RepoShareAdminGroupShares;
