import React, { useCallback, useEffect, useMemo, useState } from 'react';
import classnames from 'classnames';
import PropTypes from 'prop-types';
import OpIcon from '@/components/op-icon';
import { TREE_PANEL_SECTION_STATE_KEY } from '@/constants';
import { gettext } from '@/utils/constants';

import './index.css';

const TreeSection = ({ repoID, stateStorageKey, title, children, renderHeaderOperations, className, isHeaderDropAllowed, onHeaderDrop }) => {
  const [showChildren, setShowChildren] = useState(true);
  const [highlight, setHighlight] = useState(false);
  const [freeze, setFreeze] = useState(false);
  const [isDropActive, setIsDropActive] = useState(false);

  const storageKey = useMemo(() => `${TREE_PANEL_SECTION_STATE_KEY}_${repoID}`, [repoID]);

  useEffect(() => {
    if (!stateStorageKey) return;
    const stateString = window.localStorage.getItem(storageKey, '{}');
    const state = JSON.parse(stateString) || {};
    const currentValue = state[stateStorageKey] === false ? false : true;
    setShowChildren(currentValue);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const toggleShowChildren = useCallback((event) => {
    event.stopPropagation();
    event.nativeEvent.stopImmediatePropagation();
    const newValue = !showChildren;
    setShowChildren(newValue);
    if (!stateStorageKey) return;
    const stateString = window.localStorage.getItem(storageKey, '{}');
    const stateOldValue = JSON.parse(stateString);
    const newState = { ...stateOldValue, [stateStorageKey]: newValue };
    window.localStorage.setItem(storageKey, JSON.stringify(newState));
  }, [showChildren, storageKey, stateStorageKey]);

  const onMouseEnter = useCallback(() => {
    if (freeze) return;
    setHighlight(true);
  }, [freeze]);

  const onMouseOver = useCallback(() => {
    if (freeze) return;
    setHighlight(true);
  }, [freeze]);

  const onMouseLeave = useCallback(() => {
    if (freeze) return;
    setHighlight(false);
  }, [freeze]);

  const freezeItem = useCallback(() => {
    setFreeze(true);
    setHighlight(true);
  }, []);

  const unfreezeItem = useCallback(() => {
    setFreeze(false);
    setHighlight(false);
  }, []);

  const onHeaderDragEnter = useCallback((event) => {
    if (isHeaderDropAllowed && !isHeaderDropAllowed(event)) return;
    event.preventDefault();
    setIsDropActive(true);
  }, [isHeaderDropAllowed]);

  const onHeaderDragOver = useCallback((event) => {
    if (isHeaderDropAllowed && !isHeaderDropAllowed(event)) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = 'move';
  }, [isHeaderDropAllowed]);

  const onHeaderDragLeave = useCallback((event) => {
    if (event.currentTarget.contains(event.relatedTarget)) return;
    setIsDropActive(false);
  }, []);

  const handleHeaderDrop = useCallback((event) => {
    setIsDropActive(false);
    if (isHeaderDropAllowed && !isHeaderDropAllowed(event)) return;
    event.preventDefault();
    event.stopPropagation();
    onHeaderDrop(event);
  }, [isHeaderDropAllowed, onHeaderDrop]);

  const renderOperations = useCallback(() => {
    if (!renderHeaderOperations) {
      return null;
    }
    return renderHeaderOperations({
      freezeItem,
      unfreezeItem,
    });
  }, [renderHeaderOperations, freezeItem, unfreezeItem]);

  return (
    <div className={classnames('tree-section', className)}>
      <div
        tabIndex="0"
        className={classnames('tree-section-header', { 'tree-section-header-hover': highlight && !isDropActive, 'tree-section-header-drop': isDropActive })}
        onMouseEnter={onMouseEnter}
        onMouseOver={onMouseOver}
        onMouseLeave={onMouseLeave}
        onFocus={onMouseEnter}
        onDragEnter={onHeaderDrop ? onHeaderDragEnter : undefined}
        onDragOver={onHeaderDrop ? onHeaderDragOver : undefined}
        onDragLeave={onHeaderDrop ? onHeaderDragLeave : undefined}
        onDrop={onHeaderDrop ? handleHeaderDrop : undefined}
      >
        <span className="tree-section-header-title">{title}</span>
        <div className="tree-section-header-operations">
          {renderOperations()}
          <OpIcon
            id={`tree-fold-btn-${title}`}
            className={`tree-section-header-operation ${showChildren ? '' : 'rotate-90'}`}
            symbol="down"
            op={toggleShowChildren}
            tooltip={showChildren ? gettext('Fold') : gettext('Unfold')}
          />
        </div>
      </div>
      {showChildren && (
        <div className="tree-section-body">
          {children}
        </div>
      )}
    </div>
  );
};

TreeSection.propTypes = {
  repoID: PropTypes.string,
  stateStorageKey: PropTypes.string,
  title: PropTypes.any.isRequired,
  children: PropTypes.any,
  className: PropTypes.string,
  isHeaderDropAllowed: PropTypes.func,
  onHeaderDrop: PropTypes.func,
};

export default TreeSection;
