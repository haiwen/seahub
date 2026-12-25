import React from 'react';
import { I18nextProvider } from 'react-i18next';
import { globalHistory, LocationProvider } from '@gatsbyjs/reach-router';
import i18n from '@/_i18n/i18n-seafile-editor';
import mountPage from '@/components/mount-page';
import SysAdmin from '@/pages/sys-admin';

mountPage(
  <I18nextProvider value={i18n}>
    <LocationProvider history={globalHistory}>
      <SysAdmin />
    </LocationProvider>
  </I18nextProvider>
);
