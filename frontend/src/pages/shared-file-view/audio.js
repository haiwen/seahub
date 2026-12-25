import React from 'react';
import Audio from '@/components/file-content-view/audio';
import mountPage from '@/components/mount-page';
import SharedFileView from '@/components/shared-file-view/shared-file-view';
import SharedFileViewTip from '@/components/shared-file-view/shared-file-view-tip';

const { rawPath, err } = window.shared.pageOptions;

class SharedFileViewAudio extends React.Component {
  render() {
    return <SharedFileView content={<FileContent />} />;
  }
}

class FileContent extends React.Component {
  render() {
    if (err) {
      return <SharedFileViewTip />;
    }

    return (
      <div className="shared-file-view-body d-flex">
        <Audio src={rawPath} />
      </div>
    );
  }
}

mountPage(<SharedFileViewAudio />);
