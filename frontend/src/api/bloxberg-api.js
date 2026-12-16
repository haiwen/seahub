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

  getPdfUrl(transactionId, checksum, path = '', download = false) {
    const params = new URLSearchParams();
    if (path) {
      params.set('p', path);
    }
    if (download) {
      params.set('dl', '1');
    }
    const query = params.toString();
    return `${this.server}/api/v2.1/bloxberg/pdf/${encodeURIComponent(transactionId)}/${encodeURIComponent(checksum)}/${query ? '?' + query : ''}`;
  }

  getMetadataUrl(transactionId, checksum, path = '') {
    const query = path ? `?p=${encodeURIComponent(path)}` : '';
    return `${this.server}/api/v2.1/bloxberg/metadata/${encodeURIComponent(transactionId)}/${encodeURIComponent(checksum)}/${query}`;
  }

  getCertPageUrl(transactionId, checksum = '', path = '') {
    if (!checksum) {
      return `${this.server}/bloxberg/cert/${encodeURIComponent(transactionId)}/`;
    }
    const query = path ? `?p=${encodeURIComponent(path)}` : '';
    return `${this.server}/bloxberg/cert/${encodeURIComponent(transactionId)}/${encodeURIComponent(checksum)}/${query}`;
  }
}

const bloxbergAPI = new BloxbergAPI();
const xcsrfHeaders = Cookies.get('sfcsrftoken');
bloxbergAPI.initForSeahubUsage({ siteRoot, xcsrfHeaders });

export { bloxbergAPI };
