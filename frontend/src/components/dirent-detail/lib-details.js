import React, { useEffect, useMemo, useState } from 'react';
import PropTypes from 'prop-types';
import { bloxbergAPI } from '@/api/bloxberg-api';
import { seafileAPI } from '@/api/seafile-api';
import { CellType } from '@/constants/metadata-column';
import Formatter from '@/features/metadata/components/formatter';
import Repo from '@/models/repo';
import { gettext, enableBloxberg } from '@/utils/constants';
import { Utils } from '@/utils/utils';
import Loading from '../loading';
import toaster from '../toast';
import { Detail, Header, Body } from './detail';
import DetailItem from './detail-item';

const LibDetail = React.memo(({ currentRepoInfo, onClose, isInSearch }) => {
  const [isLoading, setLoading] = useState(true);
  const [repo, setRepo] = useState({});
  const [bloxbergCerts, setBloxbergCerts] = useState([]);
  const libIconUrl = useMemo(() => Utils.getLibIconUrl(currentRepoInfo), [currentRepoInfo]);
  const filesField = useMemo(() => ({ type: CellType.NUMBER, name: gettext('Files') }), []);
  const sizeField = useMemo(() => ({ type: CellType.SIZE, name: gettext('Size') }), []);
  const creatorField = useMemo(() => ({ type: CellType.CREATOR, name: gettext('Creator') }), []);
  const mtimeField = useMemo(() => ({ type: CellType.MTIME, name: gettext('Last modified time') }), []);
  const certsField = useMemo(() => ({ type: CellType.TEXT, name: gettext('Blockchain Certificates') }), []);

  useEffect(() => {
    setLoading(true);
    seafileAPI.getRepoInfo(currentRepoInfo.repo_id).then(res => {
      const repo = new Repo(res.data);
      setRepo(repo);
      setLoading(false);
    }).catch(error => {
      let errMessage = Utils.getErrorMsg(error);
      toaster.danger(errMessage);
    });
    if (enableBloxberg) {
      bloxbergAPI.listRepoCertificates(currentRepoInfo.repo_id).then(res => {
        setBloxbergCerts((res.data && res.data.certificates) || []);
      }).catch(() => {
        setBloxbergCerts([]);
      });
    }
  }, [currentRepoInfo.repo_id]);

  return (
    <Detail isInSearch={isInSearch}>
      <Header title={currentRepoInfo.repo_name} icon={libIconUrl} onClose={onClose} />
      <Body>
        {isLoading ?
          <div className="w-100 h-100 d-flex algin-items-center justify-content-center"><Loading /></div>
          :
          <div className="detail-content">
            <DetailItem field={filesField} value={repo.file_count || 0} className="sf-metadata-property-detail-formatter">
              <Formatter column={filesField} value={repo.file_count || 0} />
            </DetailItem>
            <DetailItem field={sizeField} value={repo.size} className="sf-metadata-property-detail-formatter">
              <Formatter column={sizeField} value={repo.size} />
            </DetailItem>
            <DetailItem field={creatorField} className="sf-metadata-property-detail-formatter">
              <Formatter
                column={creatorField}
                value={repo.owner_email}
                collaborators={[{
                  name: repo.owner_name,
                  contact_email: repo.owner_contact_email,
                  email: repo.owner_email,
                  avatar_url: repo.owner_avatar,
                }]}
              />
            </DetailItem>
            <DetailItem field={mtimeField} className="sf-metadata-property-detail-formatter">
              <Formatter column={mtimeField} value={repo.last_modified} />
            </DetailItem>
            {enableBloxberg && (
              <DetailItem field={certsField} className="sf-metadata-property-detail-formatter">
                {bloxbergCerts.length === 0 ? (
                  <span className="text-secondary small">{gettext('None')}</span>
                ) : (
                  <div className="d-flex flex-column" style={{ gap: '4px' }}>
                    {bloxbergCerts.slice(0, 5).map(cert => (
                      <div key={cert.obj_id} className="small text-truncate">
                        {cert.status === 'DONE' && cert.cert_url ? (
                          <a href={cert.cert_url} target="_blank" rel="noopener noreferrer" title={cert.transaction_id}>
                            {cert.content_name} ({cert.content_type === 'dir' ? gettext('Snapshot') : gettext('File')})
                          </a>
                        ) : (
                          <span className="text-secondary">
                            {cert.content_name} ({cert.status})
                          </span>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </DetailItem>
            )}
          </div>
        }
      </Body>
    </Detail>
  );

}, (props, nextProps) => {
  return props.currentRepoInfo.repo_id === nextProps.currentRepoInfo.repo_id;
});

LibDetail.propTypes = {
  currentRepoInfo: PropTypes.object.isRequired,
  onClose: PropTypes.func,
  isInSearch: PropTypes.bool,
};

export default LibDetail;
