import React, { useState, useCallback } from 'react';
import { Modal, ModalBody, ModalFooter, Button } from 'reactstrap';
import PropTypes from 'prop-types';
import { bloxbergAPI } from '@/api/bloxberg-api';
import SeahubModalHeader from '@/components/seahub-modal-header';
import toaster from '@/components/toast';
import { gettext } from '@/utils/constants';
import { Utils } from '@/utils/utils';

const propTypes = {
  repoID: PropTypes.string.isRequired,
  repoName: PropTypes.string.isRequired,
  toggleDialog: PropTypes.func.isRequired,
};

function CertifyLibraryDialog({ repoID, repoName, toggleDialog }) {
  const [isSubmitting, setIsSubmitting] = useState(false);

  const handleSubmit = useCallback(() => {
    if (isSubmitting) {
      return;
    }
    setIsSubmitting(true);
    bloxbergAPI.canCertify(repoID, 'dir', '/').then(() => {
      return bloxbergAPI.certify(repoID, '/', 'dir', repoName).then(() => {
        const msg = gettext('Your files within library {repoName} are being certified via the bloxberg blockchain. You will be notified once the task completes.').replace('{repoName}', repoName);
        toaster.success(msg, { duration: 5 });
        toggleDialog();
      });
    }).catch((error) => {
      const errMessage = Utils.getErrorMsg(error);
      toaster.danger(errMessage);
      setIsSubmitting(false);
    });
  }, [repoID, repoName, isSubmitting, toggleDialog]);

  return (
    <Modal isOpen={true} toggle={toggleDialog}>
      <SeahubModalHeader toggle={toggleDialog}>
        <span>{gettext('Certify')}</span>{' '}
        <span className="op-target text-truncate">{repoName}</span>
      </SeahubModalHeader>
      <ModalBody>
        <p className="mb-2">
          {gettext('Certify a snapshot of all files within this library via the bloxberg blockchain.')}
        </p>
        <p className="text-secondary small mb-0">
          {gettext('Only cryptographic SHA-256 fingerprints and basic library metadata are sent to bloxberg; your file contents never leave the server. You can view and verify the generated certificates in "Blockchain Certificates" once completed.')}
        </p>
      </ModalBody>
      <ModalFooter>
        <Button color="secondary" onClick={toggleDialog} disabled={isSubmitting}>
          {gettext('Cancel')}
        </Button>
        <Button color="primary" onClick={handleSubmit} disabled={isSubmitting}>
          {isSubmitting ? gettext('Submitting...') : gettext('Certify')}
        </Button>
      </ModalFooter>
    </Modal>
  );
}

CertifyLibraryDialog.propTypes = propTypes;

export default CertifyLibraryDialog;
