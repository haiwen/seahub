import { LocationProvider, globalHistory } from '@gatsbyjs/reach-router';
import mountPage from '@/components/mount-page';
import Institutions from '@/pages/institution-admin';

mountPage(
  <LocationProvider history={globalHistory}>
    <Institutions />
  </LocationProvider>
);
