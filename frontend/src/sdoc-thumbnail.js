import React, { Suspense } from 'react';
import { I18nextProvider } from 'react-i18next';
import i18n from '@/_i18n/i18n-sdoc-editor';
import Loading from '@/components/loading';
import mountPage from '@/components/mount-page';
import SdocThumbnail from '@/pages/sdoc-thumbnail';

mountPage(
  <I18nextProvider i18n={ i18n }>
    <Suspense fallback={<Loading />}>
      <SdocThumbnail />
    </Suspense>
  </I18nextProvider>
);
