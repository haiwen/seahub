import React from 'react';
import PropTypes from 'prop-types';
import { mediaUrl } from '@/utils/constants';
import './index.css';

function ErrorTip({ title, description, children }) {
  return (
    <div className="sf-error-tip">
      <img src={`${mediaUrl}img/error-tip.png`} alt="" className="sf-error-tip__img" />
      {title && <div className="sf-error-tip__title">{title}</div>}
      {description && <div className="sf-error-tip__description">{description}</div>}
      {children && <div className="sf-error-tip__actions">{children}</div>}
    </div>
  );
}

ErrorTip.propTypes = {
  title: PropTypes.node,
  description: PropTypes.node,
  children: PropTypes.node,
};

export default ErrorTip;
