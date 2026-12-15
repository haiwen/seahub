import React, { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import { Dropdown, DropdownItem, DropdownMenu, DropdownToggle } from 'reactstrap';
import classNames from 'classnames';
import isHotkey from 'is-hotkey';
import PropTypes from 'prop-types';
import { seafileAPI } from '@/api/seafile-api';
import { DROPDOWN_MENU_OFFSET_DEFAULT } from '@/components/dropdown/utils';
import OpIcon from '@/components/op-icon';
import { SEARCH_FILTERS_KEY } from '@/constants';
import { gettext } from '@/utils/constants';
import { Utils } from '@/utils/utils';
import Icon from '../../icon';
import ModalPortal from '../../modal-portal';
import SearchEmptyTip from '../../search-empty-tip';
import toaster from '../../toast';
import UserItem from './user-item';

import './filter-by-creator.css';

const FilterByCreator = ({ creatorList, onChange }) => {
  const [isOpen, setIsOpen] = useState(false);
  const [options, setOptions] = useState([]);
  const [selectedOptions, setSelectedOptions] = useState(creatorList || []);
  const [searchValue, setSearchValue] = useState('');
  const [isSearchLoaded, setIsSearchLoaded] = useState(false);
  const [inputFocus, setInputFocus] = useState(false);
  const inputRef = useRef(null);
  const clearButtonId = `filter-by-creator-clear-${useId().replace(/:/g, '')}`;

  const toggle = useCallback((e) => {
    setIsOpen(!isOpen);
  }, [isOpen]);

  const displayOptions = useMemo(() => {
    if (!searchValue.trim()) return null;
    return options.filter((option) => {
      return option.name.toLowerCase().includes(searchValue.toLowerCase());
    });
  }, [options, searchValue]);

  const onChangeOption = useCallback((e, option) => {
    e.preventDefault();
    e.stopPropagation();
    let updated = [...selectedOptions];
    if (!updated.some((item) => item.email === option.email)) {
      updated = [...updated, option];
    } else {
      updated = updated.filter((item) => item.email !== option.email);
    }
    setSelectedOptions(updated);
    onChange(SEARCH_FILTERS_KEY.CREATOR_LIST, updated);
    if (displayOptions.length === 1) {
      setSearchValue('');
      setOptions([]);
      setIsSearchLoaded(false);
    }
  }, [selectedOptions, displayOptions, onChange]);

  const handleCancel = useCallback((e, name, user) => {
    const updated = selectedOptions.filter((option) => option.email !== user.email);
    setSelectedOptions(updated);
    onChange(SEARCH_FILTERS_KEY.CREATOR_LIST, updated);
  }, [selectedOptions, onChange]);

  const handleInputChange = useCallback((e) => {
    const v = e.target.value;
    setSearchValue(v);
    setOptions([]);
    setIsSearchLoaded(false);
  }, []);

  const handleClearInput = useCallback((e) => {
    e.stopPropagation();
    setSearchValue('');
    setOptions([]);
    setIsSearchLoaded(false);
    inputRef.current?.focus();
  }, []);

  const handleClearKeyDown = useCallback((e) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      e.stopPropagation();
      handleClearInput(e);
    }
  }, [handleClearInput]);

  const handleInputKeyDown = useCallback((e) => {
    if (isHotkey('enter')(e)) {
      e.preventDefault();
      e.stopPropagation();
      setSearchValue('');
      setOptions([]);
      setIsSearchLoaded(false);
      toggle();
    }
  }, [toggle]);

  useEffect(() => {
    if (!searchValue.trim()) return;

    let isCancelled = false;
    setIsSearchLoaded(false);
    const getUsers = async () => {
      try {
        const res = await seafileAPI.searchUsers(searchValue);
        if (isCancelled) return;
        const userList = res.data.users.filter(user => user.name.toLowerCase().includes(searchValue.toLowerCase()));
        setOptions(userList);
        setIsSearchLoaded(true);
      } catch (err) {
        if (!isCancelled) {
          setOptions([]);
          setIsSearchLoaded(false);
          toaster.danger(Utils.getErrorMsg(err));
        }
      }
    };

    getUsers();
    return () => {
      isCancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchValue]);

  return (
    <div className="search-filter filter-by-creator-container">
      <Dropdown isOpen={isOpen} toggle={toggle}>
        <DropdownToggle
          tag="div"
          className={classNames('search-filter-toggle', {
            'active': isOpen && selectedOptions.length > 0,
            'highlighted': selectedOptions.length > 0,
          })}
          tabIndex={0}
          role="button"
          aria-haspopup={true}
          aria-expanded={isOpen}
        >
          <span className="filter-label" title={gettext('Creator')}>{gettext('Creator')}</span>
          <Icon symbol="down" className="w-3 h-3 ml-1" />
        </DropdownToggle>
        <ModalPortal>
          <DropdownMenu className="search-filter-menu filter-by-creator-menu" modifiers={[DROPDOWN_MENU_OFFSET_DEFAULT]}>
            <div className="selected-user-item-container">
              {selectedOptions.map((option) => (
                <UserItem
                  key={option.email}
                  user={option}
                  isCancellable={true}
                  onCancel={handleCancel}
                />
              ))}
            </div>
            <div className={classNames('input-container', { 'focus': inputFocus })}>
              <div className="search-input-wrapper">
                <input
                  ref={inputRef}
                  type="text"
                  placeholder={gettext('Search users')}
                  value={searchValue}
                  autoFocus
                  onChange={handleInputChange}
                  onKeyDown={handleInputKeyDown}
                  onFocus={() => setInputFocus(true)}
                  onBlur={() => setInputFocus(false)}
                />
                {searchValue && (
                  <OpIcon
                    id={clearButtonId}
                    className="search-text-clear"
                    symbol="close"
                    tooltip={gettext('Clear')}
                    onMouseDown={(e) => e.preventDefault()}
                    onKeyDown={handleClearKeyDown}
                    op={handleClearInput}
                  />
                )}
              </div>
            </div>
            {displayOptions && displayOptions.map((option) => (
              <DropdownItem
                key={option.email}
                tag="div"
                tabIndex="-1"
                onMouseDown={(e) => e.preventDefault()}
                onClick={(e) => onChangeOption(e, option)}
                toggle={false}
              >
                {isOpen && <UserItem user={option} />}
                {selectedOptions.map(item => item.email).includes(option.email) && <span className="dropdown-item-tick"><Icon symbol="check" /></span>}
              </DropdownItem>
            ))}
            {!searchValue.trim() && (
              <SearchEmptyTip
                text={gettext('Enter characters to start searching')}
                showImage={false}
              />
            )}
            {searchValue.trim() && isSearchLoaded && displayOptions && displayOptions.length === 0 && (
              <SearchEmptyTip
                text={gettext('No results')}
                showImage={false}
              />
            )}
          </DropdownMenu>
        </ModalPortal>
      </Dropdown>
    </div>
  );
};

FilterByCreator.propTypes = {
  creatorList: PropTypes.array.isRequired,
  onChange: PropTypes.func.isRequired,
};

export default FilterByCreator;
