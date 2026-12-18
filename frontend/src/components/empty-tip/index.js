import React from 'react';
import PropTypes from 'prop-types';
import { mediaUrl } from '@/utils/constants';
import './index.css';

const IMAGE_SRC = {
  lg: {
    light: 'empty-88.png',
    dark: 'empty-88-dark.png',
  },
  md: {
    light: 'empty-64.png',
    dark: 'empty-64-dark.png',
  },
  sm: {
    light: 'empty-48.png',
    dark: 'empty-48-dark.png',
  },
};

function EmptyTip({ className = '', title, text, size, children }) {
  const resolvedSize = size || (title ? 'lg' : 'md');
  const imageSrc = IMAGE_SRC[resolvedSize] || IMAGE_SRC.md;

  return (
    <div className={`empty-tip empty-tip-${resolvedSize} ${className}`}>
      <img src={`${mediaUrl}img/${imageSrc.light}`} alt="" className="no-items-img-tip empty-tip-img-light" />
      <img src={`${mediaUrl}img/${imageSrc.dark}`} alt="" className="no-items-img-tip empty-tip-img-dark" />
      {title && <span className="empty-tip-title">{title}</span>}
      {text && <span className="empty-tip-text">{text}</span>}
      {children}
    </div>
  );
}

EmptyTip.propTypes = {
  className: PropTypes.string,
  title: PropTypes.string,
  text: PropTypes.any,
  size: PropTypes.oneOf(['sm', 'md', 'lg']),
  children: PropTypes.any,
};

export default EmptyTip;
