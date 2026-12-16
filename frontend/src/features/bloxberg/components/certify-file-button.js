import React, { useState, useCallback } from 'react';
import PropTypes from 'prop-types';
import { bloxbergAPI } from '@/api/bloxberg-api';
import toaster from '@/components/toast';
import Tooltip from '@/components/tooltip';
import { gettext } from '@/utils/constants';
import { Utils } from '@/utils/utils';

import './certify-file-button.css';

const propTypes = {
  repoID: PropTypes.string.isRequired,
  filePath: PropTypes.string.isRequired,
  fileName: PropTypes.string.isRequired,
  direntId: PropTypes.string.isRequired,
};

function CertifyFileButton({ repoID, filePath, fileName, direntId }) {
  const [isSubmitting, setIsSubmitting] = useState(false);
  const buttonId = `bloxberg-certify-${direntId}`;

  const handleCertify = useCallback((e) => {
    e.preventDefault();
    e.stopPropagation();
    if (e.nativeEvent && e.nativeEvent.stopImmediatePropagation) {
      e.nativeEvent.stopImmediatePropagation();
    }
    if (isSubmitting) {
      return;
    }

    setIsSubmitting(true);
    bloxbergAPI.canCertify(repoID, 'file', filePath).then(() => {
      toaster.success(gettext('Certifying file via bloxberg blockchain...'), { duration: 3 });
      return bloxbergAPI.certify(repoID, filePath, 'file', fileName).then(() => {
        toaster.success(gettext('Certification started. You will be notified once the certificate is ready.'));
      });
    }).catch((error) => {
      const errMessage = Utils.getErrorMsg(error);
      toaster.danger(errMessage);
    }).finally(() => {
      setIsSubmitting(false);
    });
  }, [repoID, filePath, fileName, isSubmitting]);

  const handleKeyDown = useCallback((e) => {
    if (e.key === 'Enter' || e.key === ' ') {
      handleCertify(e);
    }
  }, [handleCertify]);

  return (
    <>
      <span
        id={buttonId}
        className={`op-icon bloxberg-certify-btn mr-1${isSubmitting ? ' is-submitting' : ''}`}
        role="button"
        tabIndex={0}
        aria-label={gettext('Certify via bloxberg blockchain')}
        onClick={handleCertify}
        onKeyDown={handleKeyDown}
      >
        <svg className="bloxberg-certify-icon" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <polygon points="12,2 21,19 3,19" fill="currentColor" fillOpacity="0.22" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" />
          <polygon points="12,2 21,19 12,19" fill="currentColor" fillOpacity="0.45" />
          <line x1="3" y1="22" x2="21" y2="22" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
        </svg>
      </span>
      <Tooltip target={buttonId} placement="bottom">
        {gettext('Certify your file via the bloxberg blockchain.')}
      </Tooltip>
    </>
  );
}

CertifyFileButton.propTypes = propTypes;

export default CertifyFileButton;
