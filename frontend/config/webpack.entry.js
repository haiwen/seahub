const paths = require('./paths');

const fileViewDir = '/pages/file-view';
const sharedFileViewDir = '/pages/shared-file-view';
const termsAndConditionsDir = '/pages/terms-and-conditions';

const entryFiles = {
  app: '/app.js',
  bloxbergCertificate: '/features/bloxberg/pages/bloxberg-certificate.js',
  bloxbergRepoSnapshot: '/features/bloxberg/pages/bloxberg-repo-snapshot.js',
  excalidrawEditor: '/excalidraw-editor.js',
  fileHistory: '/file-history.js',
  fileHistoryOld: '/file-history-old.js',
  fileView: `${fileViewDir}/file-view.js`,
  historyTrashFileView: '/history-trash-file-view.js',
  institutionAdmin: '/institution-admin.js',
  markdownEditor: '/markdown-editor.js',
  orgAdmin: '/org-admin.js',
  plainMarkdownEditor: '/plain-markdown-editor.js',
  repoFolderTrash: '/repo-folder-trash.js',
  repoHistory: '/repo-history.js',
  repoSnapshot: '/repo-snapshot.js',
  sdocFileHistory: '/sdoc-file-history.js',
  sdocPublishedRevision: '/sdoc-published-revision.js',
  sdocRevision: '/sdoc-revision.js',
  sdocThumbnail: '/sdoc-thumbnail.js',
  settings: '/settings.js',
  sharedDirView: '/shared-dir-view.js',
  sharedFileViewAudio: `${sharedFileViewDir}/audio.js`,
  sharedFileViewDocument: `${sharedFileViewDir}/document.js`,
  sharedFileViewExdraw: `${sharedFileViewDir}/exdraw.js`,
  sharedFileViewImage: `${sharedFileViewDir}/image.js`,
  sharedFileViewMarkdown: `${sharedFileViewDir}/markdown.js`,
  sharedFileViewPDF: `${sharedFileViewDir}/pdf.js`,
  sharedFileViewSdoc: `${sharedFileViewDir}/sdoc.js`,
  sharedFileViewSpreadsheet: `${sharedFileViewDir}/spreadsheet.js`,
  sharedFileViewSVG: `${sharedFileViewDir}/svg.js`,
  sharedFileViewText: `${sharedFileViewDir}/text.js`,
  sharedFileViewUnknown: `${sharedFileViewDir}/unknown.js`,
  sharedFileViewVideo: `${sharedFileViewDir}/video.js`,
  subscription: '/subscription.js',
  sysAdmin: '/sys-admin.js',
  sysadminRepoHistory: '/pages/sys-admin/repo-history/index.js',
  sysadminRepoSnapshot: '/pages/sys-admin/repo-snapshot/index.js',
  TCAccept: `${termsAndConditionsDir}/tc-accept.js`,
  TCView: `${termsAndConditionsDir}/tc-view.js`,
  twoFactorSetup: '/two-factor-setup.js',
  uploadLink: '/upload-link.js',
  viewFileCollaboraOnline: `${fileViewDir}/view-file-collabora-online.js`,
  viewFileDocument: `${fileViewDir}/view-file-document.js`,
  viewFileOnlyoffice: `${fileViewDir}/view-file-onlyoffice.js`,
  viewFileSdoc: `${fileViewDir}/view-file-sdoc.js`,
  viewFileSpreadsheet: `${fileViewDir}/view-file-spreadsheet.js`,
  viewFileText: `${fileViewDir}/view-file-text.js`,
  wiki: '/wiki.js',
  wiki2: '/wiki2.js',
  wikiViewer: '/pages/wiki-viewer/index.js',
};

const getEntries = (isEnvDevelopment) => {
  let entries = {};
  Object.keys(entryFiles).forEach(key => {
    let entry = [];
    if (isEnvDevelopment) {
      entry.push(require.resolve('react-dev-utils/webpackHotDevClient'));
    }
    entry.push(paths.appSrc + entryFiles[key]);

    entries[key] = entry;
  });
  return entries;
};

module.exports = getEntries;
