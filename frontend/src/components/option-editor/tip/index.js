import React from 'react';
import SearchEmptyTip from '@/components/search-empty-tip';
import { gettext } from '@/utils/constants';

import './index.css';

const Tip = ({ isSearchEnabled, hasAvailableOptions, searchValue, tip }) => {
  if (!hasAvailableOptions || !isSearchEnabled) {
    return (
      <div className="option-editor-no-results-tip option-editor-empty-tip">
        <SearchEmptyTip text={tip} />
      </div>
    );
  }

  if (searchValue) {
    return (
      <div className="option-editor-no-results-tip option-editor-empty-tip">
        <SearchEmptyTip text={gettext('No results')} />
      </div>
    );
  }

  return (
    <div className="option-editor-start-searching-tip option-editor-empty-tip">
      <SearchEmptyTip imageType="start-searching" text={gettext('Enter characters to start searching')} />
    </div>
  );
};

export default Tip;
