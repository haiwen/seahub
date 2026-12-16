import React, { Component, Fragment } from 'react';
import { Button } from 'reactstrap';
import { Link } from '@gatsbyjs/reach-router';
import PropTypes from 'prop-types';
import MainPanelTopbar from '@/components/admin/layout/main-panel-topbar';
import OrgLogsExportExcelDialog from '@/components/dialog/org-admin-logs-export-excel-dialog';
import ModalPortal from '@/components/modal-portal';
import { siteRoot, gettext } from '@/utils/constants';

import '@/css/org-logs.css';

class OrgLogs extends Component {

  constructor(props) {
    super(props);
    this.state = {
      exportDialog: null,
    };
    this.exportDialogId = 0;
  }

  static getDerivedStateFromProps({ currentTab }, { exportDialog }) {
    if (exportDialog && exportDialog.tab !== currentTab) {
      return { exportDialog: null };
    }
    return null;
  }

  openExportExcelDialog = () => {
    this.exportDialogId += 1;
    this.setState({ exportDialog: { id: this.exportDialogId, tab: this.props.currentTab } });
  };

  closeExportExcelDialog = (dialogId) => {
    this.setState(({ exportDialog }) => exportDialog?.id === dialogId ? { exportDialog: null } : null);
  };

  render() {
    const { exportDialog } = this.state;
    const { currentTab, onNavItemClick } = this.props;
    const canExport = currentTab !== 'repo-transfer' && currentTab !== 'group-member-audit';
    return (
      <Fragment>
        {canExport ?
          <MainPanelTopbar {...this.props}>
            <Button className="btn btn-secondary operation-item" onClick={this.openExportExcelDialog}>{gettext('Export Excel')}</Button>
          </MainPanelTopbar>
          :
          <MainPanelTopbar toggleSidePanel={this.props.toggleSidePanel} />
        }
        <div className="main-panel-center flex-row">
          <div className="cur-view-container h-100">
            <div className="cur-view-path org-user-nav">
              <ul className="nav gap-6">
                <li className="nav-item" onClick={onNavItemClick}>
                  <Link
                    className={`nav-link m-0 ${currentTab === 'fileaudit' ? 'active' : ''}`}
                    to={siteRoot + 'org/logadmin/'} title={gettext('File Access')}>{gettext('File Access')}
                  </Link>
                </li>
                <li className="nav-item" onClick={onNavItemClick}>
                  <Link
                    className={`nav-link m-0 ${currentTab === 'file-update' ? 'active' : ''}`}
                    to={siteRoot + 'org/logadmin/file-update/'} title={gettext('File Update')}>{gettext('File Update')}
                  </Link>
                </li>
                <li className="nav-item" onClick={onNavItemClick}>
                  <Link
                    className={`nav-link m-0 ${currentTab === 'perm-audit' ? 'active' : ''}`}
                    to={siteRoot + 'org/logadmin/perm-audit/'} title={gettext('Permission')}>{gettext('Permission')}
                  </Link>
                </li>
                <li className="nav-item" onClick={onNavItemClick}>
                  <Link
                    className={`nav-link m-0 ${currentTab === 'repo-transfer' ? 'active' : ''}`}
                    to={siteRoot + 'org/logadmin/repo-transfer/'} title={gettext('Repo Transfer')}>{gettext('Repo Transfer')}
                  </Link>
                </li>
                <li className="nav-item" onClick={onNavItemClick}>
                  <Link
                    className={`nav-link m-0 ${currentTab === 'group-member-audit' ? 'active' : ''}`}
                    to={siteRoot + 'org/logadmin/group-member-audit/'} title={gettext('Group Invite')}>{gettext('Group Invite')}
                  </Link>
                </li>
              </ul>
            </div>
            <div className="h-100 o-auto">
              {this.props.children}
            </div>
          </div>
        </div>
        {canExport && exportDialog &&
          <ModalPortal>
            <OrgLogsExportExcelDialog
              key={exportDialog.id}
              logType={exportDialog.tab}
              toggle={() => this.closeExportExcelDialog(exportDialog.id)}
            />
          </ModalPortal>
        }
      </Fragment>
    );
  }
}

const propTypes = {
  currentTab: PropTypes.string.isRequired,
  onNavItemClick: PropTypes.func.isRequired,
  children: PropTypes.any.isRequired,
};

OrgLogs.propTypes = propTypes;

export default OrgLogs;
