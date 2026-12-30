import React from 'react';
import MediaQuery from 'react-responsive';
import { Modal } from 'reactstrap';
import { Location, Router } from '@gatsbyjs/reach-router';
import { siteRoot } from '@/utils/constants';
import { Utils } from '@/utils/utils';
import AbuseReports from './abuse-reports';
import AdminLogs from './admin-logs';
import AdminLoginLogs from './admin-logs/login-logs';
import AdminOperationLogs from './admin-logs/operation-logs';
import DingtalkDepartments from './department-integration/dingtalk-departments';
import WorkWeixinDepartments from './department-integration/work-weixin-departments';
import Departments from './departments';
import Devices from './devices';
import DesktopDevices from './devices/desktop-devices';
import DeviceErrors from './devices/devices-errors';
import MobileDevices from './devices/mobile-devices';
import FileScanRecords from './file-scan-records';
import Groups from './groups';
import GroupMembers from './groups/group-members';
import GroupRepos from './groups/group-repos';
import SearchGroups from './groups/search-groups';
import Info from './info';
import Institutions from './institutions';
import InstitutionAdmins from './institutions/institution-admins';
import InstitutionInfo from './institutions/institution-info';
import InstitutionUsers from './institutions/institution-users';
import Invitations from './invitations/invitations';
import LibrariesAndLinks from './libraries-and-links';
import MainPanel from './main-panel';
import Notifications from './notifications/notifications';
import Orgs from './orgs';
import OrgAdmins from './orgs/org-admins';
import OrgGroups from './orgs/org-groups';
import OrgInfo from './orgs/org-info';
import OrgRepos from './orgs/org-repos';
import OrgUsers from './orgs/org-users';
import OrgsTrafficExceeded from './orgs/orgs-traffic-exceeded';
import SearchOrgs from './orgs/search-orgs';
import DirView from './repos/dir-view';
import SearchRepos from './repos/search-repos';
import WebSettings from './settings';
import SidePanel from './side-panel';
import StatisticLayout from './statistic';
import Logs from './sys-logs';
import FileAccessLogs from './sys-logs/file-access-logs';
import FIleTransferLogs from './sys-logs/file-transfer-log';
import FileUpdateLogs from './sys-logs/file-update-logs';
import GroupMemberAuditLogs from './sys-logs/group-member-audit-logs';
import LoginLogs from './sys-logs/login-logs';
import SharePermissionLogs from './sys-logs/share-permission-logs';
import TermsAndConditions from './terms-and-conditions';
import { UsersLayout, UserLayout } from './users';
import SearchUsers from './users/search-users';
import UserGroups from './users/user-groups';
import User from './users/user-info';
import UserLinks from './users/user-links';
import UserOwnedRepos from './users/user-repos';
import UserSharedRepos from './users/user-shared-repos';
import VirusScan from './virus-scan';
import AllVirusFiles from './virus-scan/all-virus-files';
import UnhandledVirusFiles from './virus-scan/unhandled-virus-files';

import '@/css/layout.css';
import '@/css/toolbar.css';

const getCurrentTab = (pathname) => {
  const sysPath = `${siteRoot}sys/`;
  if (!pathname.startsWith(sysPath)) {
    return '';
  }

  const [section] = pathname.slice(sysPath.length).split('/');
  switch (section) {
    case 'all-libraries':
    case 'all-wikis':
    case 'search-libraries':
    case 'system-library':
    case 'trash-libraries':
      return 'libraries';
    case 'share-links':
    case 'upload-links':
      return 'links';
    case 'search-users':
      return 'users';
    case 'search-groups':
      return 'groups';
    case 'search-organizations':
      return 'organizations';
    case 'statistics':
      return 'statistic';
    case 'terms-and-conditions':
      return 'termsandconditions';
    case 'admin-logs':
      return 'adminLogs';
    default:
      return section;
  }
};

class SysAdmin extends React.Component {
  constructor(props) {
    super(props);
    this.state = {
      isSidePanelClosed: false
    };
  }

  UNSAFE_componentWillMount() {
    if (!Utils.isDesktop()) {
      this.setState({
        isSidePanelClosed: true
      });
    }
  }

  onCloseSidePanel = () => {
    this.setState({ isSidePanelClosed: !this.state.isSidePanelClosed });
  };

  onSidePanelItemClick = () => {
    if (!Utils.isDesktop() && !this.state.isSidePanelClosed) {
      this.setState({ isSidePanelClosed: true });
    }
  };

  toggleSidePanel = () => {
    this.setState({
      isSidePanelClosed: !this.state.isSidePanelClosed
    });
  };

  renderLayout = ({ location }) => {
    const { isSidePanelClosed } = this.state;
    const commonProps = {
      toggleSidePanel: this.toggleSidePanel
    };

    return (
      <div id="main" className="sys-admin">
        <SidePanel
          isSidePanelClosed={isSidePanelClosed}
          onCloseSidePanel={this.onCloseSidePanel}
          currentTab={getCurrentTab(location.pathname)}
          onItemClick={this.onSidePanelItemClick}
        />
        <MainPanel>
          <Router className="reach-router">
            <Info path={siteRoot + 'sys/info'} {...commonProps} />
            <StatisticLayout path={`${siteRoot}sys/statistics/*`} {...commonProps} />
            <LibrariesAndLinks path={`${siteRoot}sys/*`} {...commonProps} />
            <DirView path={`${siteRoot}sys/libraries/:repoID`} {...commonProps} />
            <DirView path={`${siteRoot}sys/libraries/:repoID/:repoName/*`} {...commonProps} />
            <Devices path={`${siteRoot}sys/devices/`} {...commonProps}>
              <DesktopDevices path="desktop" />
              <MobileDevices path="mobile" />
              <DeviceErrors path="errors" />
            </Devices>
            <SearchRepos path={siteRoot + 'sys/search-libraries'} {...commonProps} />
            <WebSettings path={siteRoot + 'sys/web-settings'} {...commonProps} />
            <Notifications path={siteRoot + 'sys/notifications'} {...commonProps} />
            <Groups path={siteRoot + 'sys/groups'} {...commonProps} />
            <SearchGroups path={siteRoot + 'sys/search-groups'} {...commonProps} />
            <GroupRepos path={siteRoot + 'sys/groups/:groupID/libraries'} {...commonProps} />
            <GroupMembers path={siteRoot + 'sys/groups/:groupID/members'} {...commonProps} />
            <Departments path={siteRoot + 'sys/departments/'} {...commonProps} />
            <Orgs path={siteRoot + 'sys/organizations'} {...commonProps} />
            <OrgsTrafficExceeded path={siteRoot + 'sys/organizations/traffic-exceeded'} {...commonProps} />
            <SearchOrgs path={siteRoot + 'sys/search-organizations'} {...commonProps} />
            <OrgInfo path={siteRoot + 'sys/organizations/:orgID/info'} {...commonProps} />
            <OrgUsers path={siteRoot + 'sys/organizations/:orgID/users'} {...commonProps} />
            <OrgAdmins path={siteRoot + 'sys/organizations/:orgID/admin-users'} {...commonProps} />
            <OrgGroups path={siteRoot + 'sys/organizations/:orgID/groups'} {...commonProps} />
            <OrgRepos path={siteRoot + 'sys/organizations/:orgID/libraries'} {...commonProps} />
            <Institutions path={siteRoot + 'sys/institutions'} {...commonProps} />
            <InstitutionInfo path={siteRoot + 'sys/institutions/:institutionID/info'} {...commonProps} />
            <InstitutionUsers path={siteRoot + 'sys/institutions/:institutionID/members'} {...commonProps} />
            <InstitutionAdmins path={siteRoot + 'sys/institutions/:institutionID/admins'} {...commonProps} />
            <Logs path={`${siteRoot}sys/logs/`} {...commonProps}>
              <LoginLogs path="login" {...commonProps} />
              <FileAccessLogs path="file-access" {...commonProps} />
              <FIleTransferLogs path="repo-transfer" {...commonProps} />
              <GroupMemberAuditLogs path="group-member-audit" {...commonProps} />
              <FileUpdateLogs path="file-update" {...commonProps} />
              <SharePermissionLogs path="share-permission" {...commonProps} />
            </Logs>
            <AdminLogs path={`${siteRoot}sys/admin-logs/`} {...commonProps}>
              <AdminOperationLogs path="operation" />
              <AdminLoginLogs path="login" />
            </AdminLogs>
            <UsersLayout path={`${siteRoot}sys/users/*`} {...commonProps} tab={''} />
            <UsersLayout path={`${siteRoot}sys/users/admins`} {...commonProps} tab={'admins'} />
            <UsersLayout path={`${siteRoot}sys/users/ldap-imported/`} {...commonProps} tab={'ldap-imported'} />
            <UsersLayout path={`${siteRoot}sys/users/ldap/`} {...commonProps} tab={'ldap'} />
            <SearchUsers path={siteRoot + 'sys/search-users'} {...commonProps} />
            <UserLayout path={`${siteRoot}sys/users/:email/`} {...commonProps} >
              <User path="/" />
              <UserOwnedRepos path="owned-libraries" />
              <UserSharedRepos path="shared-libraries" />
              <UserLinks path="shared-links" />
              <UserGroups path="groups" />
            </UserLayout>
            <Invitations path={siteRoot + 'sys/invitations'} {...commonProps} />
            <TermsAndConditions path={siteRoot + 'sys/terms-and-conditions/'} {...commonProps} />
            <VirusScan path={`${siteRoot}sys/virus-files/`} {...commonProps}>
              <AllVirusFiles path="all" />
              <UnhandledVirusFiles path="unhandled" />
            </VirusScan>
            <FileScanRecords path={siteRoot + 'sys/file-scan-records'} {...commonProps} />
            <WorkWeixinDepartments path={siteRoot + 'sys/work-weixin'} {...commonProps} />
            <DingtalkDepartments path={siteRoot + 'sys/dingtalk'} {...commonProps} />
            <AbuseReports path={siteRoot + 'sys/abuse-reports'} {...commonProps} />
          </Router>
        </MainPanel>
        <MediaQuery query="(max-width: 767.8px)">
          <Modal zIndex="1030" isOpen={!isSidePanelClosed} toggle={this.toggleSidePanel} contentClassName="d-none"></Modal>
        </MediaQuery>
      </div>
    );
  };

  render() {
    return <Location>{this.renderLayout}</Location>;
  }
}

export default SysAdmin;
