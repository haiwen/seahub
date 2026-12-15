import React from 'react';
import { Link } from '@gatsbyjs/reach-router';
import PropTypes from 'prop-types';
import Icon from '@/components/icon';
import Logo from '@/components/logo';
import { gettext, siteRoot, enableSubscription, enableExternalBillingService, enableMultiADFS } from '@/utils/constants';

const propTypes = {
  isSidePanelClosed: PropTypes.bool.isRequired,
  onCloseSidePanel: PropTypes.func.isRequired,
  currentTab: PropTypes.string.isRequired,
  tabItemClick: PropTypes.func.isRequired
};

class SidePanel extends React.Component {

  renderNavItem = ({ tab, icon, label, path = tab, activeTabs = [tab] }) => {
    const activeClass = activeTabs.includes(this.props.currentTab) ? 'active' : '';
    return (
      <li className={`nav-item ${activeClass}`}>
        <Link className={`nav-link ellipsis ${activeClass}`} to={`${siteRoot}org/${path}/`} onClick={() => this.props.tabItemClick(tab)}>
          <Icon symbol={icon} />
          <span className="nav-text">{label}</span>
        </Link>
      </li>
    );
  };

  render() {
    return (
      <div className={`side-panel ${this.props.isSidePanelClosed ? '' : 'left-zero'}`}>
        <div className="side-panel-north">
          <Logo onCloseSidePanel={this.props.onCloseSidePanel}/>
        </div>
        <div className="side-panel-center">
          <div className="side-nav">
            <div className="side-nav-con">
              <h3 className="sf-heading" style={{ 'color': '#f7941d' }}>{gettext('Admin')}</h3>
              <ul className="nav nav-pills flex-column nav-container">
                {this.renderNavItem({ tab: 'info', icon: 'about', label: gettext('Info') })}
                {this.renderNavItem({ tab: 'statistics-admin', path: 'statistics-admin/file', icon: 'statistic', label: gettext('Statistic') })}
                {this.renderNavItem({ tab: 'deviceadmin', path: 'deviceadmin/desktop-devices', icon: 'devices', label: gettext('Devices') })}
                {this.renderNavItem({ tab: 'web-settings', icon: 'settings', label: gettext('Settings') })}
                {this.renderNavItem({ tab: 'repoadmin', icon: 'libraries', label: gettext('Libraries') })}
                {this.renderNavItem({ tab: 'users', path: 'useradmin', icon: 'user', label: gettext('Users'), activeTabs: ['users', 'admins'] })}
                {this.renderNavItem({ tab: 'groupadmin', icon: 'group', label: gettext('Groups') })}
                {this.renderNavItem({ tab: 'departmentadmin', icon: 'department', label: gettext('Departments') })}
                {enableSubscription &&
                  this.renderNavItem({ tab: 'subscription', icon: 'currency', label: '付费管理' })
                }
                {enableExternalBillingService &&
                  <li className="nav-item">
                    <a href={siteRoot + 'billing/'} target="_blank" rel="noreferrer" className="nav-link">
                      <Icon symbol='currency' />
                      <span className="nav-text">{gettext('Billing')}</span>
                    </a>
                  </li>
                }
                {this.renderNavItem({ tab: 'publinkadmin', icon: 'links', label: gettext('Links') })}
                {this.renderNavItem({
                  tab: 'fileaudit',
                  path: 'logadmin',
                  icon: 'activities',
                  label: gettext('Logs'),
                  activeTabs: ['fileaudit', 'file-update', 'perm-audit', 'repo-transfer', 'group-member-audit'],
                })}
                {enableMultiADFS &&
                  this.renderNavItem({ tab: 'samlconfig', icon: 'settings', label: gettext('SAML config') })
                }
              </ul>
            </div>
          </div>
        </div>
      </div>
    );
  }
}

SidePanel.propTypes = propTypes;

export default SidePanel;
