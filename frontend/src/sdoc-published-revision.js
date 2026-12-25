import React from 'react';
import { I18nextProvider } from 'react-i18next';
import i18n from '@/_i18n/i18n-sdoc-editor';
import mountPage from '@/components/mount-page';
import SdocPublishedRevision from '@/pages/sdoc-published-revision';

mountPage(
  <I18nextProvider i18n={ i18n }>
    <SdocPublishedRevision />
  </I18nextProvider>
);
