import React from 'react';
import { LocationProvider, globalHistory } from '@gatsbyjs/reach-router';
import mountPage from '@/components/mount-page';
import App from '@/pages/app';

mountPage(
  <LocationProvider history={globalHistory}>
    <App />
  </LocationProvider>
);
