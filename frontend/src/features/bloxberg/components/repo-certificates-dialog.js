import React, { useState, useEffect, useCallback } from 'react';
import { Modal, ModalBody, ModalFooter, Button } from 'reactstrap';
import PropTypes from 'prop-types';
import { bloxbergAPI } from '@/api/bloxberg-api';
import Loading from '@/components/loading';
import SeahubModalHeader from '@/components/seahub-modal-header';
import toaster from '@/components/toast';
import { gettext } from '@/utils/constants';
import dayjs from '@/utils/dayjs';
import { Utils } from '@/utils/utils';

import './repo-certificates-dialog.css';

const propTypes = {
  repoID: PropTypes.string.isRequired,
  repoName: PropTypes.string.isRequired,
  toggleDialog: PropTypes.func.isRequired,
  onCertifyLibrary: PropTypes.func,
};

function formatTxHash(tx) {
  if (!tx) {
    return '-';
  }
  if (tx.length <= 18) {
    return tx;
  }
  return `${tx.slice(0, 10)}...${tx.slice(-6)}`;
}

function renderStatusBadge(status, errorMsg) {
  if (status === 'DONE') {
    return <span className="bloxberg-cert-badge bloxberg-cert-badge-done">{gettext('Certified')}</span>;
  }
  if (status === 'IN_PROGRESS' || status === 'SUBMITTING' || status === 'CERTIFIED') {
    return <span className="bloxberg-cert-badge bloxberg-cert-badge-progress">{gettext('In Progress')}</span>;
  }
  if (status === 'NEEDS_VERIFICATION') {
    return (
      <span className="bloxberg-cert-badge bloxberg-cert-badge-progress" title={errorMsg || ''}>
        {gettext('Needs Verification')}
      </span>
    );
  }
  if (status === 'PDF_FAILED') {
    return (
      <span className="bloxberg-cert-badge bloxberg-cert-badge-failed" title={errorMsg || ''}>
        {gettext('PDF Failed')}
      </span>
    );
  }
  return (
    <span className="bloxberg-cert-badge bloxberg-cert-badge-failed" title={errorMsg || ''}>
      {gettext('Failed')}
    </span>
  );
}

function RepoCertificatesDialog({ repoID, repoName, toggleDialog, onCertifyLibrary }) {
  const [isLoading, setIsLoading] = useState(true);
  const [certificates, setCertificates] = useState([]);
  const [errorMsg, setErrorMsg] = useState('');
  const [retryingObjId, setRetryingObjId] = useState(null);

  const loadCertificates = useCallback(() => {
    setIsLoading(true);
    setErrorMsg('');
    bloxbergAPI.listRepoCertificates(repoID).then((res) => {
      setCertificates(res.data.certificates || []);
      setIsLoading(false);
    }).catch((error) => {
      const msg = Utils.getErrorMsg(error);
      setErrorMsg(msg);
      setIsLoading(false);
      toaster.danger(msg);
    });
  }, [repoID]);

  const handleRetryPdf = useCallback((objId) => {
    setRetryingObjId(objId);
    bloxbergAPI.retryCertificatePdf(objId).then(() => {
      toaster.success(gettext('PDF regeneration started.'));
      setRetryingObjId(null);
      loadCertificates();
    }).catch((error) => {
      setRetryingObjId(null);
      toaster.danger(Utils.getErrorMsg(error));
    });
  }, [loadCertificates]);

  useEffect(() => {
    loadCertificates();
  }, [loadCertificates]);

  return (
    <Modal isOpen={true} toggle={toggleDialog} className="bloxberg-certs-modal" size="lg">
      <SeahubModalHeader toggle={toggleDialog}>
        <span>{gettext('Blockchain Certificates')}</span>{' '}
        <span className="op-target text-truncate">{repoName}</span>
      </SeahubModalHeader>
      <ModalBody>
        <div className="bloxberg-certs-toolbar">
          <span className="text-secondary small">
            {gettext('bloxberg blockchain certification history for this library')}
          </span>
          <div className="d-flex align-items-center" style={{ gap: '8px' }}>
            {onCertifyLibrary && (
              <Button color="primary" size="sm" onClick={onCertifyLibrary}>
                {gettext('Certify Library')}
              </Button>
            )}
            <Button color="secondary" size="sm" outline onClick={loadCertificates} disabled={isLoading}>
              {gettext('Refresh')}
            </Button>
          </div>
        </div>

        {isLoading ? (
          <Loading />
        ) : errorMsg ? (
          <p className="error text-center my-4">{errorMsg}</p>
        ) : certificates.length === 0 ? (
          <div className="bloxberg-certs-empty">
            <p className="mb-1">{gettext('No blockchain certificates yet.')}</p>
            <p className="small mb-0">
              {gettext('Certify a single file from the file list or certify the entire library snapshot to create an immutable proof of existence.')}
            </p>
          </div>
        ) : (
          <div className="bloxberg-certs-table-wrapper">
            <table className="table table-hover bloxberg-certs-table">
              <thead>
                <tr>
                  <th width="22%">{gettext('Name')}</th>
                  <th width="10%">{gettext('Type')}</th>
                  <th width="12%">{gettext('Status')}</th>
                  <th width="22%">{gettext('Transaction')}</th>
                  <th width="18%">{gettext('Created')}</th>
                  <th width="16%">{gettext('Operations')}</th>
                </tr>
              </thead>
              <tbody>
                {certificates.map((cert) => (
                  <tr key={cert.obj_id}>
                    <td className="text-truncate" style={{ maxWidth: '200px' }} title={cert.path || cert.content_name}>
                      {cert.content_name}
                    </td>
                    <td>
                      <span className="bloxberg-cert-type-tag">
                        {cert.content_type === 'dir' ? gettext('Library') : gettext('File')}
                      </span>
                    </td>
                    <td>{renderStatusBadge(cert.status, cert.error_msg)}</td>
                    <td>
                      {cert.transaction_id && cert.explorer_url ? (
                        <a
                          href={cert.explorer_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="bloxberg-tx-hash"
                          title={cert.transaction_id}
                        >
                          {formatTxHash(cert.transaction_id)}
                        </a>
                      ) : (
                        <span className="bloxberg-tx-hash text-secondary">{formatTxHash(cert.transaction_id)}</span>
                      )}
                    </td>
                    <td className="text-nowrap text-secondary">
                      {cert.created ? dayjs(cert.created).format('YYYY-MM-DD HH:mm') : '-'}
                    </td>
                    <td>
                      {cert.status === 'DONE' && (
                        <div className="bloxberg-cert-actions">
                          {cert.cert_url && (
                            <a href={cert.cert_url} target="_blank" rel="noopener noreferrer">
                              {cert.content_type === 'dir' ? gettext('View Snapshot') : gettext('Verify')}
                            </a>
                          )}
                          {cert.pdf_url && (
                            <a href={`${cert.pdf_url}${cert.pdf_url.includes('?') ? '&' : '?'}dl=1`} download>
                              {gettext('PDF')}
                            </a>
                          )}
                        </div>
                      )}
                      {cert.can_retry_pdf && (
                        <div className="bloxberg-cert-actions">
                          <button
                            type="button"
                            className="btn btn-link btn-sm p-0"
                            disabled={retryingObjId !== null}
                            onClick={() => handleRetryPdf(cert.obj_id)}
                          >
                            {gettext('Retry PDF')}
                          </button>
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </ModalBody>
      <ModalFooter>
        <Button color="secondary" onClick={toggleDialog}>
          {gettext('Close')}
        </Button>
      </ModalFooter>
    </Modal>
  );
}

RepoCertificatesDialog.propTypes = propTypes;

export default RepoCertificatesDialog;
