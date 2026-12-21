import React, { useEffect, useMemo, useState } from 'react';
import { Button, ButtonGroup } from 'reactstrap';
import PropTypes from 'prop-types';
import DateTimePicker from '@/components/date-and-time-picker';
import ErrorTip from '@/components/error-tip';
import { gettext } from '@/utils/constants';
import dayjs from '@/utils/dayjs';
import { Utils } from '@/utils/utils';
import EmptyTip from '../../../empty-tip';
import Loading from '../../../loading';
import Paginator from '../../../paginator';
import toaster from '../../../toast';
import AIStatisticsDetailDialog from './detail-dialog';
import '@/css/system-stat.css';

const propTypes = {
  defaultGroupBy: PropTypes.string.isRequired,
  detailOptionsMap: PropTypes.object.isRequired,
  enableOverview: PropTypes.bool,
  groupLabel: PropTypes.string,
  listFetcher: PropTypes.func.isRequired,
  detailFetcher: PropTypes.func.isRequired,
  overviewFetcher: PropTypes.func,
  showOrgColumn: PropTypes.bool,
  tabs: PropTypes.array.isRequired,
};

const formatCredit = (value) => Number(value || 0).toFixed(2);

const getSearchParamNumber = (name, defaultValue) => {
  if (typeof window === 'undefined') {
    return defaultValue;
  }

  const value = parseInt(new URL(window.location.href).searchParams.get(name) || `${defaultValue}`, 10);
  return Number.isNaN(value) ? defaultValue : value;
};

const buildCondition = (groupBy, item) => {
  const condition = {};
  if (item.org_id !== null && item.org_id !== undefined) {
    condition.org_id = item.org_id;
  }

  if (groupBy === 'repo') {
    condition.repo_id = item.repo_id;
    return condition;
  }
  if (groupBy === 'group') {
    condition.group_id = item.group_id;
    return condition;
  }
  if (groupBy === 'org') {
    condition.org_id = item.org_id;
    return condition;
  }
  return condition;
};

const getDefaultPage = () => {
  return getSearchParamNumber('page', 1);
};

const getDefaultPerPage = () => {
  return getSearchParamNumber('per_page', 25);
};

const renderOwnerText = (name, repoOwner) => {
  if (name && repoOwner && name !== repoOwner) {
    return `${name}`;
  }
  return name || repoOwner || '';
};

const AIStatisticsPage = ({
  defaultGroupBy,
  detailOptionsMap,
  enableOverview = false,
  groupLabel,
  listFetcher,
  detailFetcher,
  overviewFetcher,
  showOrgColumn = false,
  tabs,
}) => {
  const [groupBy, setGroupBy] = useState(defaultGroupBy);
  const [queryMode, setQueryMode] = useState('date');
  const [date, setDate] = useState(dayjs().format('YYYY-MM-DD'));
  const [month, setMonth] = useState(dayjs().format('YYYY-MM'));
  const [currentPage, setCurrentPage] = useState(getDefaultPage);
  const [perPage, setPerPage] = useState(getDefaultPerPage);
  const [isLoading, setLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState('');
  const [items, setItems] = useState([]);
  const [hasNextPage, setHasNextPage] = useState(false);
  const [detailConfig, setDetailConfig] = useState(null);
  const [overviewData, setOverviewData] = useState({
    summary: null,
    scenario: [],
    month: [],
    date: [],
  });

  useEffect(() => {
    if (enableOverview && groupBy === 'overview') {
      setLoading(true);
      setErrorMessage('');
      Promise.all([
        overviewFetcher(),
        overviewFetcher('scenario'),
        overviewFetcher('month'),
        overviewFetcher('date'),
      ]).then(([summaryRes, scenarioRes, monthRes, dateRes]) => {
        setOverviewData({
          summary: summaryRes.data,
          scenario: scenarioRes.data.results || [],
          month: monthRes.data.results || [],
          date: dateRes.data.results || [],
        });
        setLoading(false);
      }).catch((error) => {
        const errorMessage = Utils.getErrorMsg(error);
        toaster.danger(errorMessage);
        setErrorMessage(errorMessage);
        setLoading(false);
      });
      return;
    }

    setLoading(true);
    setErrorMessage('');
    const dateParam = queryMode === 'date' ? date : null;
    const monthParam = queryMode === 'month' ? month.replace('-', '') : null;
    listFetcher(dateParam, monthParam, groupBy, currentPage, perPage).then((res) => {
      const results = Array.isArray(res.data.results) ? res.data.results : [];
      const count = Number(res.data.count || 0);
      setItems(results);
      setHasNextPage(Utils.hasNextPage(currentPage, perPage, count));
      setLoading(false);
    }).catch((error) => {
      const errorMessage = Utils.getErrorMsg(error);
      toaster.danger(errorMessage);
      setErrorMessage(errorMessage);
      setLoading(false);
    });
  }, [currentPage, date, enableOverview, groupBy, listFetcher, month, overviewFetcher, perPage, queryMode]);

  const columns = useMemo(() => {
    if (groupBy === 'repo') {
      const nextColumns = [
        { key: 'repo_name', name: gettext('Library') },
        { key: 'repo_id', name: gettext('Library ID') },
        { key: 'owner_display', name: gettext('Owner') },
      ];
      if (showOrgColumn) {
        nextColumns.push({ key: 'org_display', name: gettext('Team') });
      }
      nextColumns.push({ key: 'total_credit_used', name: gettext('Credit used') });
      nextColumns.push({ key: 'actions', name: gettext('Details') });
      return nextColumns;
    }
    if (groupBy === 'group') {
      const nextColumns = [
        { key: 'group_display', name: groupLabel },
        { key: 'creator_display', name: gettext('Creator') },
      ];
      if (showOrgColumn) {
        nextColumns.push({ key: 'org_display', name: gettext('Team') });
      }
      nextColumns.push({ key: 'total_credit_used', name: gettext('Credit used') });
      nextColumns.push({ key: 'actions', name: gettext('Details') });
      return nextColumns;
    }
    if (groupBy === 'org') {
      return [
        { key: 'org_display', name: gettext('Team') },
        { key: 'creator_display', name: gettext('Creator') },
        { key: 'total_credit_used', name: gettext('Credit used') },
        { key: 'actions', name: gettext('Details') },
      ];
    }
    return [];
  }, [groupBy, groupLabel, showOrgColumn]);

  const columnWidths = useMemo(() => {
    const hasLibraryId = columns.some(column => column.key === 'repo_id');
    if (!hasLibraryId) {
      return [];
    }
    const defaultWidth = 100 / columns.length;
    return columns.map((column) => {
      if (column.key === 'repo_id') {
        return defaultWidth * 1.5;
      }
      if (column.key === 'total_credit_used' || column.key === 'actions') {
        return defaultWidth * 0.75;
      }
      return defaultWidth;
    });
  }, [columns]);

  const openDetails = (item) => {
    setDetailConfig({
      condition: buildCondition(groupBy, item),
      detailOptions: detailOptionsMap[groupBy] || [],
      title: gettext('AI usage details'),
    });
  };

  const renderCell = (item, key) => {
    if (key === 'owner_display') {
      if (item.group_name) {
        return item.group_name;
      }
      return renderOwnerText(item.nickname, item.repo_owner);
    }
    if (key === 'org_display') {
      return item.org_name || (item.org_id ? `${gettext('Team')} #${item.org_id}` : '');
    }
    if (key === 'group_display') {
      return item.group_name || item.group_id || '';
    }
    if (key === 'creator_display') {
      return renderOwnerText(item.creator_name, item.creator);
    }
    if (key === 'total_credit_used') {
      return formatCredit(item.total_credit_used);
    }
    if (key === 'actions') {
      return (
        <Button color="link" className="p-0 justify-content-start" onClick={() => openDetails(item)}>
          {gettext('View')}
        </Button>
      );
    }
    return item[key] || '';
  };

  const renderOverviewTable = (title, titleKey, valueKey, data) => (
    <div className="border rounded p-3 h-100">
      <h5 className="mb-3">{title}</h5>
      {data.length === 0 && <EmptyTip text={gettext('No record')} />}
      {data.length > 0 && (
        <table className="w-100">
          <thead>
            <tr>
              <th>{titleKey}</th>
              <th>{gettext('Credit used')}</th>
            </tr>
          </thead>
          <tbody>
            {data.map((item, index) => (
              <tr key={`${title}-${index}`}>
                <td>{item[valueKey]}</td>
                <td>{formatCredit(item.total_credit_used)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );

  return (
    <>
      <div className="ai-statistics-tabs mb-4" role="tablist">
        {tabs.map((tab) => (
          <Button
            key={tab.value}
            color="link"
            className={`ai-statistics-tab${groupBy === tab.value ? ' active' : ''}`}
            role="tab"
            aria-selected={groupBy === tab.value}
            onClick={() => {
              setGroupBy(tab.value);
              setCurrentPage(1);
            }}
          >
            {tab.label}
          </Button>
        ))}
      </div>
      {groupBy !== 'overview' && (
        <div className="d-flex align-items-center flex-wrap mb-4">
          <ButtonGroup size="sm" className="ai-statistics-query mr-5">
            <Button
              color="secondary"
              className={`ai-statistics-query-button${queryMode === 'date' ? ' is-selected' : ''}`}
              onClick={() => {
                setQueryMode('date');
                setCurrentPage(1);
              }}
            >
              {gettext('By date')}
            </Button>
            <Button
              color="secondary"
              className={`ai-statistics-query-button statistic-button-joined${queryMode === 'month' ? ' is-selected' : ''}`}
              onClick={() => {
                setQueryMode('month');
                setCurrentPage(1);
              }}
            >
              {gettext('By month')}
            </Button>
          </ButtonGroup>
          {queryMode === 'date' && (
            <>
              <span className="ai-statistics-query-label mr-2">{gettext('Date')}</span>
              <DateTimePicker
                showHourAndMinute={false}
                inputWidth={180}
                inputHeight={32}
                tabIndex={0}
                value={date ? dayjs(date) : null}
                disabledDate={() => false}
                onChange={(value) => {
                  setDate(value?.format('YYYY-MM-DD') || '');
                  setCurrentPage(1);
                }}
              />
            </>
          )}
          {queryMode === 'month' && (
            <>
              <span className="ai-statistics-query-label mr-2">{gettext('Month')}</span>
              <DateTimePicker
                mode="month"
                showHourAndMinute={false}
                inputWidth={180}
                inputHeight={32}
                tabIndex={0}
                value={month ? dayjs(`${month}-01`) : null}
                disabledDate={() => false}
                onChange={(value) => {
                  setMonth(value?.format('YYYY-MM') || '');
                  setCurrentPage(1);
                }}
              />
            </>
          )}
        </div>
      )}
      {isLoading && <Loading />}
      {!isLoading && errorMessage && <ErrorTip title={errorMessage} />}
      {!isLoading && !errorMessage && enableOverview && groupBy === 'overview' && overviewData.summary && (
        <>
          <div className="row mb-4">
            <div className="col-md-3 mb-3">
              <div className="border rounded p-3 h-100">
                <div className="text-secondary mb-2">{gettext('Current month')}</div>
                <div className="h4 mb-0">{formatCredit(overviewData.summary.current_month_credit)}</div>
              </div>
            </div>
            <div className="col-md-3 mb-3">
              <div className="border rounded p-3 h-100">
                <div className="text-secondary mb-2">{gettext('Last month')}</div>
                <div className="h4 mb-0">{formatCredit(overviewData.summary.last_month_credit)}</div>
              </div>
            </div>
            <div className="col-md-3 mb-3">
              <div className="border rounded p-3 h-100">
                <div className="text-secondary mb-2">{gettext('Last month same day')}</div>
                <div className="h4 mb-0">{formatCredit(overviewData.summary.last_month_same_day_credit)}</div>
              </div>
            </div>
            <div className="col-md-3 mb-3">
              <div className="border rounded p-3 h-100">
                <div className="text-secondary mb-2">{gettext('Month on month change')}</div>
                <div className="h4 mb-0">{formatCredit(overviewData.summary.month_on_month_change)}</div>
              </div>
            </div>
          </div>
          <div className="row">
            <div className="col-lg-4 mb-4">
              {renderOverviewTable(gettext('By scenario'), gettext('Scenario'), 'scenario', overviewData.scenario)}
            </div>
            <div className="col-lg-4 mb-4">
              {renderOverviewTable(gettext('By month'), gettext('Month'), 'month', overviewData.month)}
            </div>
            <div className="col-lg-4 mb-4">
              {renderOverviewTable(gettext('By day'), gettext('Date'), 'date', overviewData.date)}
            </div>
          </div>
        </>
      )}
      {!isLoading && !errorMessage && (!enableOverview || groupBy !== 'overview') && items.length === 0 && (
        <EmptyTip text={gettext('No record')} />
      )}
      {!isLoading && !errorMessage && (!enableOverview || groupBy !== 'overview') && items.length > 0 && (
        <>
          <table className="w-100">
            {groupBy === 'repo' && (
              <colgroup>
                {columns.map((column, index) => (
                  <col key={column.key} style={{ width: `${columnWidths[index]}%` }} />
                ))}
              </colgroup>
            )}
            <thead>
              <tr>
                {columns.map((column) => (
                  <th key={column.key} className={column.key === 'repo_id' ? 'ai-statistics-library-id' : undefined}>
                    {column.name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {items.map((item, index) => (
                <tr key={`${groupBy}-${index}`}>
                  {columns.map((column) => (
                    <td key={column.key} className={column.key === 'repo_id' ? 'ai-statistics-library-id' : undefined}>
                      {renderCell(item, column.key)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
          <Paginator
            gotoPreviousPage={() => setCurrentPage(currentPage - 1)}
            gotoNextPage={() => setCurrentPage(currentPage + 1)}
            currentPage={currentPage}
            hasNextPage={hasNextPage}
            curPerPage={perPage}
            resetPerPage={(nextPerPage) => {
              setPerPage(nextPerPage);
              setCurrentPage(1);
            }}
          />
        </>
      )}
      {detailConfig && (
        <AIStatisticsDetailDialog
          condition={detailConfig.condition}
          detailOptions={detailConfig.detailOptions}
          loadDetails={detailFetcher}
          onToggle={() => setDetailConfig(null)}
          title={detailConfig.title}
        />
      )}
    </>
  );
};

AIStatisticsPage.propTypes = propTypes;

export default AIStatisticsPage;
