import React from 'react';
import PropTypes from 'prop-types';
import { mediaUrl } from '@/utils/constants';
import './index.css';

const IMAGE_TYPE = {
  NO_RESULTS: 'no-results',
  START_SEARCHING: 'start-searching',
};

const NO_RESULTS_IMAGE_SRC = {
  sm: {
    light: 'no-results-48.png',
    dark: 'no-results-48-dark.png',
  },
  md: {
    light: 'no-results-64.png',
    dark: 'no-results-64-dark.png',
  },
  lg: {
    light: 'no-results-88.png',
    dark: 'no-results-88-dark.png',
  },
};

const START_SEARCHING_IMAGE_SRC = {
  light: 'start-searching.png',
  dark: 'start-searching-dark.png',
};

const SearchEmptyTip = ({ text, showImage = true, imageType = IMAGE_TYPE.NO_RESULTS, size = 'sm' }) => {
  const resolvedSize = NO_RESULTS_IMAGE_SRC[size] ? size : 'sm';
  const imageSrc = imageType === IMAGE_TYPE.START_SEARCHING
    ? START_SEARCHING_IMAGE_SRC
    : NO_RESULTS_IMAGE_SRC[resolvedSize];
  return (
    <div className={`search-empty-tip search-empty-tip-${resolvedSize} ${showImage ? '' : 'search-empty-tip-text-only'}`}>
      {showImage &&
        <>
          <img
            src={`${mediaUrl}img/${imageSrc.light}`}
            alt=""
            className="search-empty-tip-img search-empty-tip-img-light"
          />
          <img
            src={`${mediaUrl}img/${imageSrc.dark}`}
            alt=""
            className="search-empty-tip-img search-empty-tip-img-dark"
          />
        </>
      }
      {text && <span className="search-empty-tip-text">{text}</span>}
    </div>
  );
};

SearchEmptyTip.propTypes = {
  text: PropTypes.oneOfType([PropTypes.string, PropTypes.node]),
  showImage: PropTypes.bool,
  imageType: PropTypes.oneOf(Object.values(IMAGE_TYPE)),
  size: PropTypes.oneOf(['sm', 'md', 'lg']),
};

export default SearchEmptyTip;
