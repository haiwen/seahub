import React, { Component } from 'react';
import MediaQuery from 'react-responsive';
import { Modal } from 'reactstrap';
import { EventBus, EXTERNAL_EVENT } from '@seafile/seafile-sdoc-editor';
import throttle from 'lodash.throttle';
import SDocServerApi from '@/api/sdoc-server-api';
import wikiAPI from '@/api/wiki-api';
import ResizeBar from '@/components/resize-bar';
import {
  DRAG_HANDLER_HEIGHT, INIT_SIDE_PANEL_RATE, MAX_SIDE_PANEL_RATE_IN_WIKI, MIN_SIDE_PANEL_RATE
} from '@/components/resize-bar/constants';
import toaster from '@/components/toast';
import { wikiId, siteRoot, isWiki2, seadocServerUrl, wikiPermission } from '@/utils/constants';
import { eventBus } from '@/utils/event-bus';
import LocalStorage from '@/utils/local-storage-utils';
import { Utils } from '@/utils/utils';
import MainPanel from './main-panel';
import WikiConfig from './models/wiki-config';
import SidePanel from './side-panel';
import { getNamePaths } from './utils';
import PageUtils from './wiki-nav/page-utils';

import '@/css/layout.css';
import '@/css/toolbar.css';
import '@/css/search.css';
import './wiki.css';

class Wiki extends Component {
  constructor(props) {
    super(props);
    this.state = {
      path: '',
      pathExist: true,
      isSidePanelOpen: false,
      isDataLoading: false,
      editorContent: {},
      permission: '',
      isConfigLoading: true,
      currentPageId: '',
      currentPageLocked: false,
      config: new WikiConfig({}),
      repoId: '',
      seadoc_access_token: '',
      assets_url: '',
      wikiRepoId: null,
      isUpdateBySide: false,

      // for resizing side/main panels
      inResizing: false,
      sidePanelRate: parseFloat(localStorage.getItem('sf_wiki_side_panel_rate') || INIT_SIDE_PANEL_RATE),
    };
    this.resizeBarRef = React.createRef();
    this.dragHandlerRef = React.createRef();
    this.imagePreview = null;
    this.imagePreviewHistoryId = 0;
    this.isClosingImagePreview = false;
    this.pendingWikiPage = null;
  }

  componentDidMount() {
    this.getWikiConfig();
    window.addEventListener('popstate', this.onPopstate);
    const eventBus = EventBus.getInstance();
    this.unsubscribeOpenWikiPageLink = eventBus.subscribe('open_wiki_page_id_link', ({ page_id }) => {
      this.setCurrentPage(page_id);
    });
    this.unsubscribeImagePreviewOpened = eventBus.subscribe(EXTERNAL_EVENT.IMAGE_PREVIEWER_OPENED, this.onImagePreviewOpened);
    this.unsubscribeImagePreviewClosed = eventBus.subscribe(EXTERNAL_EVENT.IMAGE_PREVIEWER_CLOSED, this.onImagePreviewClosed);
    if (window.history.state?.wikiImagePreviewId) {
      this.isClosingImagePreview = true;
      window.history.back();
    }
  }

  componentDidUpdate(prevProps, prevState) {
    if (prevState.currentPageId !== '' && prevState.currentPageId !== this.state.currentPageId) {
      if (!Utils.isDesktop()) {
        this.mobileCloseSidePanel();
      }
    }
  }

  componentWillUnmount() {
    window.removeEventListener('popstate', this.onPopstate);
    this.unsubscribeOpenWikiPageLink && this.unsubscribeOpenWikiPageLink();
    this.unsubscribeImagePreviewOpened && this.unsubscribeImagePreviewOpened();
    this.unsubscribeImagePreviewClosed && this.unsubscribeImagePreviewClosed();
    this.imagePreview = null;
    this.pendingWikiPage = null;
  }

  saveCurrentScrollPosition = () => {
    const scrollContainer = document.getElementById('sdoc-scroll-container');
    if (!scrollContainer || !this.state.currentPageId || window.history.state?.wikiImagePreviewId) return;
    window.history.replaceState({
      ...window.history.state,
      pageId: this.state.currentPageId,
      path: this.state.path,
      scrollTop: scrollContainer.scrollTop,
    }, '', window.location.href);
  };

  onPopstate = (e) => {
    if (this.isClosingImagePreview) {
      this.isClosingImagePreview = false;
      if (this.pendingWikiPage) {
        const { pageId, callback } = this.pendingWikiPage;
        this.pendingWikiPage = null;
        this.setCurrentPage(pageId, callback);
        return;
      }
      if (this.imagePreview && (!e.state || e.state.pageId === this.state.currentPageId)) {
        this.onImagePreviewOpened(this.imagePreview, true);
        return;
      }
    }
    if (this.imagePreview) {
      this.closeImagePreviewer();
      if (!e.state || e.state.pageId === this.state.currentPageId) return;
    }
    if (e.state && e.state.wikiImagePreviewId) {
      // Closed previews cannot be reopened through browser history.
      window.history.back();
      return;
    }
    setTimeout(() => {
      if (e.state) {
        const { pageId } = e.state;
        const viaPopstate = true;
        this.setCurrentPage(pageId, undefined, viaPopstate);
      }
    }, 0);
  };

  onImagePreviewOpened = ({ editor }, restorePreview = false) => {
    if (!restorePreview && Utils.isDesktop()) return;
    this.imagePreview = {
      editor,
      pageId: this.state.currentPageId,
      historyId: ++this.imagePreviewHistoryId,
    };
    if (this.isClosingImagePreview) return;
    window.history.pushState({
      ...window.history.state,
      pageId: this.state.currentPageId,
      path: this.state.path,
      wikiImagePreviewId: this.imagePreview.historyId,
    }, '', window.location.href);
  };

  onImagePreviewClosed = ({ editor }) => {
    const imagePreview = this.imagePreview;
    if (!imagePreview || imagePreview.editor !== editor) return;
    this.imagePreview = null;
    if (
      window.history.state?.wikiImagePreviewId === imagePreview.historyId &&
      this.state.currentPageId === imagePreview.pageId &&
      !this.isClosingImagePreview
    ) {
      this.isClosingImagePreview = true;
      window.history.back();
    }
  };

  closeImagePreviewer = () => {
    const { editor } = this.imagePreview;
    this.imagePreview = null;
    const eventBus = EventBus.getInstance();
    eventBus.dispatch(EXTERNAL_EVENT.CLOSE_IMAGE_PREVIEWER, { editor });
  };

  setNavConfig = (config, wikiRepoId) => {
    const { pages, navigation } = config;
    const newPages = JSON.parse(JSON.stringify(pages));
    newPages.map((item) => {
      const { path, isDir } = getNamePaths(config, item.id);
      item['path'] = path;
      item['doc_uuid'] = item['docUuid'];
      item['pageId'] = item['id'];
      item['wikiRepoId'] = wikiRepoId;
      item['isDir'] = isDir;
      return item;
    });
    window.wiki.config['navConfig'] = {
      pages: newPages,
      navigation,
    };
  };

  getWikiConfig = () => {
    let wikiAPIConfig;
    if (wikiPermission === 'public') {
      wikiAPIConfig = wikiAPI.getWiki2PublishConfig(wikiId);
    } else {
      wikiAPIConfig = wikiAPI.getWiki2Config(wikiId);
    }
    wikiAPIConfig.then(res => {
      const { wiki_config, repo_id, id: wikiRepoId } = res.data.wiki;
      const config = new WikiConfig(wiki_config || {});
      this.setNavConfig(config, wikiRepoId);
      this.setState({
        config,
        isConfigLoading: false,
        repoId: repo_id,
        wikiRepoId,
      }, () => {
        if (config.navigation.length === 0) return;
        let pageId = this.getFirstPageId(config);
        let openedByUrl = false;
        // opened by url
        const urlPageId = location.pathname.split('/').filter(item => !!item).pop();
        if (urlPageId && urlPageId.length === 4 && PageUtils.getPageById(config.pages, urlPageId)) {
          pageId = urlPageId;
          openedByUrl = true;
        }
        if (pageId) {
          this.setCurrentPage(pageId, undefined, openedByUrl);
        }
      });
    }).catch((error) => {
      let errorMsg = Utils.getErrorMsg(error);
      toaster.danger(errorMsg);
      this.setState({
        isConfigLoading: false,
      });
    });
  };

  updateWikiConfig = (wikiConfig) => {
    this.setState({ config: new WikiConfig(wikiConfig || {}) });
  };

  updatePageLock = (pageId, locked) => {
    wikiAPI.updateWiki2PageLock(wikiId, pageId, locked).then(res => {
      this.setState(prevState => {
        const updatedPages = prevState.config.pages.map(page => {
          if (page.id === pageId) {
            return {
              ...page,
              locked: res.data.is_locked
            };
          }
          return page;
        });

        return {
          currentPageLocked: res.data.is_locked,
          config: new WikiConfig({
            ...prevState.config,
            pages: updatedPages
          })
        };
      });
      const currentPage = PageUtils.getPageById(this.state.config.pages, pageId);
      this.updateSdocPage(currentPage.id, currentPage.path);
    }).catch((error) => {
      let errorMsg = Utils.getErrorMsg(error);
      toaster.danger(errorMsg);
    });
  };

  getFirstPageId = (config) => {
    if (!config || !Array.isArray(config.navigation)) return '';
    const firstPage = config.navigation[0] || {};
    return firstPage.id;
  };

  getSdocFileContent = (docUuid, accessToken) => {
    const config = {
      docUuid,
      sdocServer: seadocServerUrl,
      accessToken,
    };
    window.seafile = { docUuid };
    const sdocServerApi = new SDocServerApi(config);
    sdocServerApi.getDocContent().then(res => {
      this.setState({
        isDataLoading: false,
        editorContent: res.data,
      });
    }).catch(error => {
      let errorMsg = Utils.getErrorMsg(error);
      toaster.danger(errorMsg);
    });
  };

  mobileCloseSidePanel = () => {
    this.setState({ isSidePanelOpen: false });
  };

  mobileOpenSidePanel = () => {
    this.setState({ isSidePanelOpen: true });
  };

  getCurrentPageId = () => {
    return this.state.currentPageId;
  };

  updateSdocPage = (pageId, filePath) => {
    this.setState({
      isDataLoading: true,
    });
    let getWikiPage;
    if (wikiPermission === 'public') {
      getWikiPage = wikiAPI.getWiki2PublishPage(wikiId, pageId);
    } else {
      getWikiPage = wikiAPI.getWiki2Page(wikiId, pageId);
    }

    getWikiPage.then(res => {
      const { permission, seadoc_access_token, assets_url } = res.data;
      this.setState({
        permission,
        seadoc_access_token,
        assets_url,
        path: filePath,
      });
      const docUuid = assets_url.slice(assets_url.lastIndexOf('/') + 1);
      this.getSdocFileContent(docUuid, seadoc_access_token);
    }).catch(error => {
      let errorMsg = Utils.getErrorMsg(error);
      toaster.danger(errorMsg);
    });
  };

  cacheHistoryFiles = (docUuid, name, pageId, icon) => {
    let arr = [];
    const { wikiRepoId, config } = this.state; // different from repoId
    const { path, isDir } = getNamePaths(config, pageId);
    const recentFiles = LocalStorage.getItem('wiki-recent-files', []);
    const newFile = {
      doc_uuid: docUuid,
      name,
      wikiRepoId,
      pageId,
      icon,
      path,
      isDir
    };
    if (recentFiles.length) {
      if (recentFiles.length === 50) {
        recentFiles.pop();
      }

      const fileIndex = recentFiles.findIndex((item) => item.doc_uuid === docUuid);
      if (fileIndex !== -1) {
        recentFiles.splice(fileIndex, 1);
      }
      let newRecentFiles = recentFiles.slice(0);
      arr = [newFile, ...newRecentFiles];
    } else {
      arr.push(newFile);
    }
    LocalStorage.setItem('wiki-recent-files', arr);
  };

  setCurrentPage = (pageId, callback, viaPopstate) => {
    if (pageId === this.state.currentPageId) {
      callback && callback();
      return;
    }
    if (this.isClosingImagePreview && !viaPopstate) {
      this.pendingWikiPage = { pageId, callback };
      return;
    }
    const { config } = this.state;
    const { pages } = config;
    const currentPage = PageUtils.getPageById(pages, pageId);
    if (!currentPage) {
      callback && callback();
      return;
    }
    if (!viaPopstate) {
      this.saveCurrentScrollPosition();
    }
    if (this.imagePreview) {
      this.closeImagePreviewer();
    }
    const { path, id, name, docUuid, icon } = currentPage;
    if (path !== this.state.path) {
      this.updateSdocPage(pageId, path);
    }
    this.setState({
      currentPageId: pageId,
      path: path,
      currentPageLocked: currentPage.locked,
    }, () => {
      callback && callback();
      eventBus.dispatch('update-wiki-current-page');
    });
    this.cacheHistoryFiles(docUuid, name, id, icon);
    this.updateDocumentTitle(name);

    if (viaPopstate) {
      return false;
    }
    const historyMethod = window.history.state?.wikiImagePreviewId ? 'replaceState' : 'pushState';
    const oldUrl = window.location.pathname.substring(siteRoot.length);
    if (oldUrl.includes('wiki/publish')) {
      let customUrl = oldUrl.split('/')[2];
      let newUrl = `${siteRoot}wiki/publish/${customUrl}/${pageId}/`;
      window.history[historyMethod]({ url: newUrl, path, pageId: pageId }, '', newUrl);
    } else {
      let newUrl = `${siteRoot}${isWiki2 ? 'wikis/' : 'published/'}${wikiId}/${pageId}/`;
      window.history[historyMethod]({ url: newUrl, path, pageId: pageId }, '', newUrl);
    }
  };

  getNewWikiConfigs = (pageId, newPage) => {
    if (this.state.currentPageId === pageId) {
      this.updateDocumentTitle(newPage.name);
    }
    const { config } = this.state;
    let pages = config.pages;
    let newPages = pages.map(page => {
      if (page.id === pageId) {
        return { ...page, ...newPage };
      }
      return page;
    });

    const newConfig = { ...config, pages: newPages };
    return newConfig;
  };

  updatePageConfig = (pageId, newPage) => {
    wikiAPI.updateWiki2PageConfig(wikiId, pageId, newPage).then(res => {
      // nothing todo
    }).catch((error) => {
      let errorMsg = Utils.getErrorMsg(error);
      toaster.danger(errorMsg);
    });
  };

  updatePageConfigByThrottle = throttle((pageId, newPage) => {
    wikiAPI.updateWiki2PageConfig(wikiId, pageId, newPage).then(res => {
      // nothing todo
    }).catch((error) => {
      let errorMsg = Utils.getErrorMsg(error);
      toaster.danger(errorMsg);
    });
  }, 1000);

  onUpdatePageName = (pageId, name) => {
    const newConfig = this.getNewWikiConfigs(pageId, { name });
    this.setState({
      config: new WikiConfig(newConfig),
      isUpdateBySide: true,
    }, () => {
      this.updatePageConfig(pageId, { name });
    });

    setTimeout(() => {
      this.setState({ isUpdateBySide: false });
    }, 300);
  };

  onUpdatePageConfig = (pageId, newPage) => {
    const wikiConfig = this.getNewWikiConfigs(pageId, newPage);
    this.setState({ config: new WikiConfig(wikiConfig) }, () => {
      if (newPage.icon || newPage.cover_img_url) {
        this.updatePageConfig(pageId, newPage);
        return;
      }
      this.updatePageConfigByThrottle(pageId, newPage);
    });
  };

  updateDocumentTitle = (newTitle) => {
    document.title = newTitle;
  };

  onResizeMouseUp = () => {
    if (this.state.inResizing) {
      this.setState({
        inResizing: false
      });
    }
    localStorage.setItem('sf_wiki_side_panel_rate', this.state.sidePanelRate);
  };

  onResizeMouseDown = () => {
    this.setState({
      inResizing: true
    });
  };

  onResizeMouseMove = (e) => {
    let rate = e.nativeEvent.clientX / window.innerWidth;
    this.setState({
      sidePanelRate: Math.max(Math.min(rate, MAX_SIDE_PANEL_RATE_IN_WIKI), MIN_SIDE_PANEL_RATE),
    });
  };

  onResizeMouseOver = (event) => {
    if (!this.dragHandlerRef.current) return;
    const { top } = this.resizeBarRef.current.getBoundingClientRect();
    const dragHandlerRefTop = event.pageY - top - DRAG_HANDLER_HEIGHT / 2;
    this.setDragHandlerTop(dragHandlerRefTop);
  };

  setDragHandlerTop = (top) => {
    this.dragHandlerRef.current.style.top = top + 'px';
  };

  render() {
    const isDesktop = Utils.isDesktop();
    const { sidePanelRate, inResizing } = this.state;
    const mainPanelStyle = {
      userSelect: inResizing ? 'none' : '',
      flex: sidePanelRate ? `1 0 ${(1 - sidePanelRate) * 100}%` : `0 0 ${100 - INIT_SIDE_PANEL_RATE * 100}%`,
    };
    const sidePanelStyle = {
      userSelect: inResizing ? 'none' : '',
      flex: sidePanelRate ? `0 0 ${sidePanelRate * 100}%` : `0 0 ${INIT_SIDE_PANEL_RATE * 100}%`,
    };

    return (
      <div id="main" className="wiki-main position-relative"
        onMouseMove={inResizing ? this.onResizeMouseMove : null}
        onMouseUp={this.onResizeMouseUp}
      >
        <SidePanel
          isLoading={this.state.isConfigLoading}
          isSidePanelOpen={this.state.isSidePanelOpen}
          config={this.state.config}
          updateWikiConfig={this.updateWikiConfig}
          getWikiConfig={this.getWikiConfig}
          setCurrentPage={this.setCurrentPage}
          getCurrentPageId={this.getCurrentPageId}
          onUpdatePageName={this.onUpdatePageName}
          style={sidePanelStyle}
        />
        {isDesktop &&
        <ResizeBar
          resizeBarRef={this.resizeBarRef}
          dragHandlerRef={this.dragHandlerRef}
          resizeBarStyle={{ left: `calc(${sidePanelRate ? sidePanelRate * 100 + '%' : `${INIT_SIDE_PANEL_RATE * 100}%`} - 1px)` }}
          dragHandlerStyle={{ height: DRAG_HANDLER_HEIGHT }}
          onResizeMouseDown={this.onResizeMouseDown}
          onResizeMouseOver={this.onResizeMouseOver}
        />
        }
        <MainPanel
          mobileOpenSidePanel={this.mobileOpenSidePanel}
          path={this.state.path}
          config={this.state.config}
          currentPageId={this.state.currentPageId}
          pathExist={this.state.pathExist}
          isDataLoading={this.state.isDataLoading}
          editorContent={this.state.editorContent}
          permission={this.state.permission}
          seadoc_access_token={this.state.seadoc_access_token}
          assets_url={this.state.assets_url}
          onUpdatePageConfig={this.onUpdatePageConfig}
          currentPageLocked={this.state.currentPageLocked}
          updatePageLock={this.updatePageLock}
          setCurrentPage={this.setCurrentPage}
          isUpdateBySide={this.state.isUpdateBySide}
          style={mainPanelStyle}
        />
        <MediaQuery query="(max-width: 767.8px)">
          <Modal
            zIndex="1030"
            isOpen={this.state.isSidePanelOpen}
            toggle={this.mobileCloseSidePanel}
            contentClassName="d-none"
          >
          </Modal>
        </MediaQuery>
      </div>
    );
  }
}

export default Wiki;
