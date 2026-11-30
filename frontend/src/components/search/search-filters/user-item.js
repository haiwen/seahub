import React from 'react';
import PropTypes from 'prop-types';
import { gettext, mediaUrl } from '@/utils/constants';
import OpIcon from '../../op-icon';

const UserItem = ({ user, isCancellable, onCancel }) => {
  return (
    <div className="user-item">
      <img src={user.avatar_url || `${mediaUrl}avatars/default.png`} alt={user.name} className="user-avatar" />
      <span className="user-name text-truncate" title={user.name}>{user.name}</span>
      {isCancellable && (
        <OpIcon
          className="user-remove"
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ' ') {
              e.preventDefault();
              e.stopPropagation();
              onCancel(e, user.name, user);
            }
          }}
          op={(e) => {
            e.stopPropagation();
            onCancel(e, user.name, user);
          }}
          symbol="close"
          title={gettext('Delete')}
        />
      )}
    </div>
  );
};

UserItem.propTypes = {
  user: PropTypes.object.isRequired,
  isCancellable: PropTypes.bool,
  onCancel: PropTypes.func,
};

export default UserItem;
