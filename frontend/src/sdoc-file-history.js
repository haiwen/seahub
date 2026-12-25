import React from 'react';
import { I18nextProvider } from 'react-i18next';
import i18n from '@/_i18n/i18n-sdoc-editor';
import mountPage from '@/components/mount-page';
import SdocFileHistory from '@/pages/sdoc-file-history';

mountPage(
  <I18nextProvider i18n={ i18n }>
    <SdocFileHistory />
  </I18nextProvider>
);
