import { setupCustomer, customerId } from './customer.js';
import { setupNavigation, highlight, storeUrl } from './navigation.js';
import { loadPhotos, creditsPage } from './images.js';
import { loadRecommendations, renderHome, refreshGuest } from './recommendations.js';
import { setupSearch, resetSearch, setupDetails, details, grid, findProduct } from './products.js';
import { showBasket, changeQuantity, updateCount } from './basket.js';

const dialog = document.querySelector('dialog');
const panel = document.querySelector('#panel');
const toast = document.querySelector('#toast');
const isBasket = () => location.pathname === '/basket';
const basketUrl = '/basket' + location.search;
let panelVersion = 0;
let toastTimer;

function openPanel(markup, type) {
  const version = ++panelVersion;
  dialog.dataset.type = type;
  panel.innerHTML = markup;
  if (!dialog.open) dialog.showModal();
  dialog.scrollTop = 0;
  return () => dialog.open && version === panelVersion;
}

function notify(message) {
  clearTimeout(toastTimer);
  toast.textContent = message;
  toastTimer = setTimeout(() => { toast.textContent = ''; }, 1800);
}

function basket() {
  if (isBasket()) {
    document.querySelectorAll('dialog[open]').forEach(el => el.close());
    window.scrollTo(0, 0);
  } else location.assign(basketUrl);
}

function home(tab = 'all') {
  if (isBasket()) {
    location.assign(storeUrl);
    return;
  }
  const hash = tab === 'all' ? '' : '#' + tab;
  if (location.hash !== hash) location.hash = hash;
  else renderSection();
}

function renderSection(event) {
  document.title = 'SmartBasket · Your groceries';
  const tab = location.hash.slice(1) || 'all';
  resetSearch();
  if (tab === 'orders') {
    history.replaceState(null, '', storeUrl);
    renderHome();
    if (customerId) document.querySelector('#ordersButton').click();
  } else {
    renderHome(tab);
    if (tab === 'all' && event !== 'initial') refreshGuest();
  }
  window.scrollTo(0, 0);
}

function beginSearch() {
  if (isBasket()) loadRecommendations().then(() => {
    if (document.querySelector("#filterBar").hidden) renderSection("initial");
  });
  if (location.hash || isBasket()) history.replaceState(null, '', storeUrl);
  highlight('search');
  document.title = 'SmartBasket · Search';
  window.scrollTo(0, 0);
}

function handleClick(event) {
  const button = event.target.closest('button');
  if (!button) return;
  const data = button.dataset;
  if (data.tab) return home(data.tab);
  if (data.product) return details(Number(data.product), openPanel);
  if (data.shift) {
    const track = button.closest('section').querySelector('.shelf');
    track.scrollBy({ left: Number(data.shift) * track.clientWidth * 0.8, behavior: 'smooth' });
    return;
  }
  const id = Number(data.plus || data.minus || data.remove);
  if (!id) return;
  const product = findProduct(id);
  const delta = data.remove ? 0 : data.plus ? 1 : -1;
  if (!changeQuantity(product, delta)) return;
  if (isBasket()) showBasket(grid);
  else if (!dialog.open) refreshGuest();
  if (!dialog.open) notify(delta > 0 ? 'Added to basket' : delta === 0 ? 'Product removed' : 'Basket updated');
}

async function start() {
  setupNavigation();
  setupCustomer();
  setupDetails(basket);
  updateCount();
  dialog.addEventListener('close', refreshGuest);
  document.querySelector('.close').onclick = () => dialog.close();
  document.querySelector('#basket').onclick = basket;
  document.querySelector('#credits').onclick = () => openPanel(creditsPage(), 'credits');
  document.querySelector('#discover').onclick = () => home('discovery');
  document.addEventListener('click', handleClick);
  window.addEventListener('hashchange', renderSection);
  window.addEventListener('pageshow', event => {
    if (event.persisted) location.reload();
  });

  const cartPage = isBasket();
  document.querySelector('#hero').hidden = true;
  if (cartPage) {
    document.title = 'SmartBasket · My basket';
    highlight('cart');
  }
  await Promise.all([loadPhotos(), cartPage ? null : loadRecommendations()]);
  setupSearch(home, beginSearch);
  if (cartPage) showBasket(grid);
  else renderSection('initial');
}

start();
