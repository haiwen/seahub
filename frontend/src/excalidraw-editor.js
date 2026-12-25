import React, { Suspense } from 'react';
import FileView from '@/components/file-view/file-view';
import Loading from '@/components/loading';
import mountPage from '@/components/mount-page';
import ExcaliEditor from '@/pages/excalidraw-editor';

const ViewFileExcaliEditor = () => {
  return (
    <FileView content={<ExcaliEditor />} isOnlyofficeFile={true} />
  );
};

mountPage(
  <Suspense fallback={<Loading />}>
    <ViewFileExcaliEditor />
  </Suspense>
);
