import { customerId } from './customer.js';

const icons = {
  home: 'M3 10 12 3l9 7v11h-6v-7H9v7H3z',
  personalized: 'M12 2l3 7 7 3-7 3-3 7-3-7-7-3 7-3z',
  discovery: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M16 8l-2 6-6 2 2-6z',
  buy_again: 'M4 10V8a3 3 0 0 1 3-3h13l-3-3m3 3-3 3M20 14v2a3 3 0 0 1-3 3H4l3 3m-3-3 3-3',
  popular: 'M2 18l7-7 4 4 9-10M15 5h7v7',
  cart: 'M2 9h20l-3 12H5zM6 9l4-6m8 6-4-6M10 13v4m4-4v4',
  orders: 'M5 3h14v19l-4-2-3 2-3-2-4 2zM9 8h6m-6 5h5',
  analytics: 'M3 3v18h18M8 16v-5m5 5V5m5 11V8',
};

const query = customerId ? '?customer=' + customerId : '';
export const storeUrl = '/' + query;
const sidebar = document.querySelector('#sidebar');
const toggle = document.querySelector('#menuToggle');
const shade = document.querySelector('#shade');
const compact = matchMedia('(max-width: 1000px)');

function link(key, label, url) {
  return `<a data-page="${key}" href="${url}">
    <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true">
      <path d="${icons[key]}" fill="none" stroke="currentColor" stroke-width="1.8"
            stroke-linecap="round" stroke-linejoin="round"/>
    </svg>${label}</a>`;
}

export function highlight(page) {
  for (const item of sidebar.querySelectorAll('a')) {
    if (item.dataset.page === page) item.setAttribute('aria-current', 'page');
    else item.removeAttribute('aria-current');
  }
}

function setMenu(open) {
  document.body.classList.toggle('menuOpen', open);
  shade.hidden = !open;
  toggle.setAttribute('aria-expanded', String(open));
  sidebar.inert = compact.matches && !open;
  document.querySelector('main').inert = open;
  if (open) sidebar.querySelector('a').focus();
}

export function setupNavigation() {
  sidebar.innerHTML = `
    <small>SHOPPING</small>
    ${link('home', 'Home', storeUrl)}
    ${customerId ? link('personalized', 'For you', storeUrl + '#personalized') : ''}
    ${customerId ? link('buy_again', 'Buy again', storeUrl + '#buy_again') : ''}
    ${customerId ? link('discovery', 'New to you', storeUrl + '#discovery') : ''}
    ${link('popular', 'Popular products', storeUrl + '#popular')}
    <small>MY SHOPPING</small>
    ${link('cart', 'My basket', '/basket' + query)}
    ${customerId ? link('orders', 'My orders', storeUrl + '#orders') : ''}
    <small>INSIGHTS</small>
    ${link('analytics', 'Analytics dashboard', '/analytics' + query)}`;

  setMenu(false);
  compact.addEventListener('change', () => setMenu(false));
  toggle.onclick = () => setMenu(shade.hidden);
  shade.onclick = () => setMenu(false);
  sidebar.addEventListener('click', event => {
    if (!event.target.closest('a')) return;
    setMenu(false);
    if (event.target.closest('[data-page="orders"]') && document.querySelector('#ordersButton')) {
      event.preventDefault();
      document.querySelector('#ordersButton').click();
    }
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && !shade.hidden) {
      setMenu(false);
      toggle.focus();
    }
  });
  const up = document.querySelector("#toTop");
  up.onclick = () => window.scrollTo(0, 0);
  window.addEventListener("scroll", () => { up.hidden = window.scrollY < 550; }, { passive: true });
  if (location.pathname === '/analytics') highlight('analytics');
}
