import axios from 'axios';
import Cookies from 'js-cookie';
import { siteRoot } from '@/utils/constants';

class BloxbergAPI {

  initForSeahubUsage({ siteRoot: root, xcsrfHeaders }) {
    if (root && root.charAt(root.length - 1) === '/') {
      this.server = root.substring(0, root.length - 1);
    } else {
      this.server = root || '';
    }

    this.req = axios.create({
      headers: {
        'X-CSRFToken': xcsrfHeaders,
      },
    });
    return this;
  }

  canCertify(repoID, type, path) {
    const url = this.server + '/api/v2.1/bloxberg/can-certify/';
    return this.req.post(url, {
      repo_id: repoID,
      type,
      path,
    });
  }

  certify(repoID, path, type, name) {
    const url = this.server + '/api/v2.1/bloxberg/certify/';
    return this.req.post(url, {
      repo_id: repoID,
      path,
      type,
      name,
    });
  }

  listRepoCertificates(repoID) {
    const url = this.server + '/api/v2.1/bloxberg/repos/' + encodeURIComponent(repoID) + '/certificates/';
    return this.req.get(url);
  }

  retryCertificatePdf(certObjId) {
    const url = `${this.server}/api/v2.1/bloxberg/certificates/${encodeURIComponent(certObjId)}/retry-pdf/`;
    return this.req.post(url);
  }

  listSnapshotDir(certObjId, path = '/') {
    const url = `${this.server}/api/v2.1/bloxberg/certificates/${encodeURIComponent(certObjId)}/dir/`;
    return this.req.get(url, { params: { path } });
  }

  getPdfUrl(certObjId, download = false) {
    const query = download ? '?dl=1' : '';
    return `${this.server}/api/v2.1/bloxberg/certificates/${encodeURIComponent(certObjId)}/pdf/${query}`;
  }

  getMetadataUrl(certObjId) {
    return `${this.server}/api/v2.1/bloxberg/certificates/${encodeURIComponent(certObjId)}/metadata/`;
  }

  getCertPageUrl(certObjId) {
    return `${this.server}/bloxberg/cert/${encodeURIComponent(certObjId)}/`;
  }
}

const bloxbergAPI = new BloxbergAPI();
const xcsrfHeaders = Cookies.get('sfcsrftoken');
bloxbergAPI.initForSeahubUsage({ siteRoot, xcsrfHeaders });

export { bloxbergAPI };
