import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Dropdown, DropdownItem, DropdownMenu, DropdownToggle } from 'reactstrap';
import classNames from 'classnames';
import isHotkey from 'is-hotkey';
import PropTypes from 'prop-types';
import { seafileAPI } from '@/api/seafile-api';
import { DROPDOWN_MENU_OFFSET_DEFAULT } from '@/components/dropdown/utils';
import { SEARCH_FILTERS_KEY } from '@/constants';
import { gettext } from '@/utils/constants';
import { Utils } from '@/utils/utils';
import Icon from '../../icon';
import ModalPortal from '../../modal-portal';
import OpIcon from '../../op-icon';
import SearchEmptyTip from '../../search-empty-tip';
import toaster from '../../toast';
import UserItem from './user-item';

import './filter-by-creator.css';

const FilterByCreator = ({ creatorList, onChange }) => {
  const [isOpen, setIsOpen] = useState(false);
  const [options, setOptions] = useState([]);
  const [selectedOptions, setSelectedOptions] = useState(creatorList || []);
  const [searchValue, setSearchValue] = useState('');
  const [inputFocus, setInputFocus] = useState(false);

  const toggle = useCallback((e) => {
    setIsOpen(!isOpen);
  }, [isOpen]);

  const displayOptions = useMemo(() => {
    if (!searchValue) return null;
    return options.filter((option) => {
      return option.name.toLowerCase().includes(searchValue.toLowerCase());
    });
  }, [options, searchValue]);

  const onChangeOption = useCallback((e) => {
    e.preventDefault();
    e.stopPropagation();
    const name = Utils.getEventData(e, 'toggle') ?? e.currentTarget.getAttribute('data-toggle');
    let updated = [...selectedOptions];
    if (!updated.some((item) => item.name === name)) {
      const newOption = options.find((option) => option.name === name);
      updated = [...updated, newOption];
    } else {
      updated = updated.filter((option) => option.name !== name);
    }
    setSelectedOptions(updated);
    onChange(SEARCH_FILTERS_KEY.CREATOR_LIST, updated);
    if (displayOptions.length === 1) {
      setSearchValue('');
    }
  }, [selectedOptions, displayOptions, options, onChange]);

  const handleCancel = useCallback((e, name) => {
    const updated = selectedOptions.filter((option) => option.name !== name);
    setSelectedOptions(updated);
    onChange(SEARCH_FILTERS_KEY.CREATOR_LIST, updated);
  }, [selectedOptions, onChange]);

  const handleInputChange = useCallback((e) => {
    const v = e.target.value;
    setSearchValue(v);
    if (!v) {
      setOptions([]);
    }
  }, []);

  const handleClearInput = useCallback((e) => {
    e.stopPropagation();
    setSearchValue('');
    setOptions([]);
  }, []);

  const handleInputKeyDown = useCallback((e) => {
    if (isHotkey('enter')(e)) {
      e.preventDefault();
      e.stopPropagation();
      setSearchValue('');
      toggle();
    }
  }, [toggle]);

  useEffect(() => {
    if (!searchValue) return;

    const getUsers = async () => {
      try {
        const res = await seafileAPI.searchUsers(searchValue);
        const userList = res.data.users.filter(user => user.name.toLowerCase().includes(searchValue.toLowerCase()));
        setOptions(userList);
      } catch (err) {
        toaster.danger(Utils.getErrorMsg(err));
      }
    };

    getUsers();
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
                  key={option.name}
                  user={option}
                  isCancellable={true}
                  onCancel={handleCancel}
                />
              ))}
            </div>
            <div className={classNames('input-container', { 'focus': inputFocus })}>
              <div className="search-input-wrapper">
                <input
                  type="text"
                  placeholder={gettext('Search user')}
                  value={searchValue}
                  autoFocus
                  onChange={handleInputChange}
                  onKeyDown={handleInputKeyDown}
                  onFocus={() => setInputFocus(true)}
                  onBlur={() => setInputFocus(false)}
                />
                {searchValue && (
                  <OpIcon
                    className="search-text-clear"
                    symbol="close"
                    title={gettext('Clear')}
                    onMouseDown={(e) => e.preventDefault()}
                    op={handleClearInput}
                  />
                )}
              </div>
            </div>
            {displayOptions && displayOptions.map((option) => (
              <DropdownItem
                key={option.name}
                tag="div"
                tabIndex="-1"
                data-toggle={option.name}
                onMouseDown={(e) => e.preventDefault()}
                onClick={onChangeOption}
                toggle={false}
              >
                {isOpen && <UserItem user={option} />}
                {selectedOptions.map(item => item.email).includes(option.email) && <span className="dropdown-item-tick"><Icon symbol="check" /></span>}
              </DropdownItem>
            ))}
            {(!displayOptions || displayOptions.length === 0) && (
              <SearchEmptyTip
                text={searchValue.trim() ? gettext('No results') : gettext('Enter characters to start searching')}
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
