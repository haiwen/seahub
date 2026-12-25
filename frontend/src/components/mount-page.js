import { createRoot } from 'react-dom/client';

export default function mountPage(element, containerId = 'wrapper') {
  createRoot(document.getElementById(containerId)).render(element);
}
