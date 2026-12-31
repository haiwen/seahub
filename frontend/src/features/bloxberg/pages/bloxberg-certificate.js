import React from 'react';
import { createRoot } from 'react-dom/client';
import PDFViewer from '@/components/pdf-viewer';
import toaster from '@/components/toast';
import {
  gettext,
  siteRoot,
  mediaUrl,
  logoPath,
  logoWidth,
  logoHeight,
  siteTitle,
} from '@/utils/constants';

import '@/css/pdf-file-view.css';
import './bloxberg-certificate.css';

const pageOptions = (window.bloxbergCertificate && window.bloxbergCertificate.pageOptions) || {};
const {
  repoId,
  repoName,
  contentName,
  repoDesc,
  authors,
  year,
  created,
  checksum,
  path,
  transactionId,
  explorerUrl,
  pdfUrl,
  metadataUrl,
  historyFileUrl,
} = pageOptions;

class BloxbergCertificatePage extends React.Component {

  handleCopyChecksum = () => {
    if (!checksum) {
      return;
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(checksum).then(() => {
        toaster.success(gettext('SHA-256 checksum copied to clipboard.'));
      }).catch(() => {});
    }
  };

  render() {
    const title = contentName || repoName || gettext('bloxberg Certificate');
    const repoUrl = repoId && repoName
      ? `${siteRoot}library/${repoId}/${encodeURIComponent(repoName)}/`
      : siteRoot;
    const pdfDownloadUrl = pdfUrl
      ? `${pdfUrl}${pdfUrl.includes('?') ? '&' : '?'}dl=1`
      : '';

    return (
      <div className="bloxberg-cert-page h-100 d-flex flex-column">
        <div className="bloxberg-cert-header top-header d-flex justify-content-between align-items-center">
          <a href={siteRoot}>
            <img
              src={mediaUrl + logoPath}
              height={logoHeight}
              width={logoWidth}
              title={siteTitle}
              alt="logo"
            />
          </a>
          <a href={repoUrl} className="btn btn-outline-secondary btn-sm">
            {gettext('Back to Library')}
          </a>
        </div>

        <div className="bloxberg-cert-summary">
          <div className="container-fluid">
            <div className="row justify-content-center">
              <div className="col-lg-7 col-md-12 mb-3 mb-lg-0">
                <div className="bloxberg-cert-card">
                  <div className="bloxberg-cert-title-row">
                    <h1 className="bloxberg-cert-title">{title}</h1>
                    <span className="bloxberg-cert-verified-pill">
                      {gettext('bloxberg Certified')}
                    </span>
                  </div>

                  {repoDesc && (
                    <p className="text-secondary small mb-3">{repoDesc}</p>
                  )}

                  <div className="bloxberg-cert-meta-table">
                    {repoName && (
                      <div className="bloxberg-cert-meta-row">
                        <span className="bloxberg-cert-meta-label">{gettext('Library')}</span>
                        <span className="bloxberg-cert-meta-value">
                          <a href={repoUrl}>{repoName}</a>
                          {path && path !== '/' && <span className="text-secondary ml-2">({path})</span>}
                        </span>
                      </div>
                    )}
                    {authors && (
                      <div className="bloxberg-cert-meta-row">
                        <span className="bloxberg-cert-meta-label">{gettext('Author(s)')}</span>
                        <span className="bloxberg-cert-meta-value">{authors}</span>
                      </div>
                    )}
                    {(created || year) && (
                      <div className="bloxberg-cert-meta-row">
                        <span className="bloxberg-cert-meta-label">{gettext('Certified At')}</span>
                        <span className="bloxberg-cert-meta-value">{created || year}</span>
                      </div>
                    )}
                    {checksum && (
                      <div className="bloxberg-cert-meta-row">
                        <span className="bloxberg-cert-meta-label">{gettext('SHA-256')}</span>
                        <span className="bloxberg-cert-meta-value bloxberg-mono">
                          {checksum}
                          <button
                            type="button"
                            className="btn btn-link btn-sm p-0 ml-2 align-baseline"
                            onClick={this.handleCopyChecksum}
                          >
                            {gettext('Copy')}
                          </button>
                        </span>
                      </div>
                    )}
                    <div className="bloxberg-cert-meta-row">
                      <span className="bloxberg-cert-meta-label">{gettext('Transaction')}</span>
                      <span className="bloxberg-cert-meta-value bloxberg-mono">
                        {explorerUrl ? (
                          <a href={explorerUrl} target="_blank" rel="noopener noreferrer">
                            {transactionId}
                          </a>
                        ) : (
                          transactionId
                        )}
                      </span>
                    </div>
                  </div>

                  <div className="bloxberg-cert-btn-group">
                    {pdfDownloadUrl && (
                      <a href={pdfDownloadUrl} download className="btn btn-primary btn-sm">
                        {gettext('Download Certificate (PDF)')}
                      </a>
                    )}
                    {historyFileUrl && (
                      <a href={historyFileUrl} download className="btn btn-outline-primary btn-sm">
                        {gettext('Download Certified File')}
                      </a>
                    )}
                    {metadataUrl && (
                      <a href={metadataUrl} download="metadata.json" className="btn btn-outline-secondary btn-sm">
                        {gettext('Download Proof JSON')}
                      </a>
                    )}
                  </div>
                </div>
              </div>

              <div className="col-lg-4 col-md-12">
                <div className="bloxberg-verifier-card">
                  <div className="bloxberg-verifier-heading">
                    {gettext('Blockchain Verification')}
                  </div>
                  <blockcerts-verifier
                    display-mode="card"
                    src={metadataUrl}
                  >
                  </blockcerts-verifier>
                </div>
              </div>
            </div>
          </div>
        </div>

        <div className="file-view-content flex-1 pdf-file-view bloxberg-pdf-section">
          <PDFViewer />
        </div>
      </div>
    );
  }
}

const root = createRoot(document.getElementById('wrapper'));
root.render(<BloxbergCertificatePage />);
