import { basketTotal, formatPrice } from './pricing.js';
import { customerId } from './customer.js';
import { getShelves, getSuggestions } from './api.js';

const storageKey = 'smartbasket.cart.' + customerId;
const cart = new Map();

// Read the original object format so previously saved baskets still work.
try {
  const saved = JSON.parse((customerId ? localStorage : sessionStorage).getItem(storageKey) || '{}');
  for (const item of Object.values(saved)) {
    if (
      Number.isSafeInteger(item?.product_id) &&
      item.product_id > 0 &&
      Number.isSafeInteger(item.qty) &&
      item.qty > 0
    ) {
      cart.set(item.product_id, item);
    }
  }
} catch {
  console.warn('Saved basket unavailable. Using an in-memory basket.');
}

export const basketIds = () => [...cart.keys()];

export function controls(id) {
  const qty = cart.get(id)?.qty;
  if (!qty) return `<button data-plus="${id}">+ Add to basket</button>`;
  return `<button data-minus="${id}" aria-label="Remove one">−</button>
    <span>${qty}</span><button data-plus="${id}" aria-label="Add one">+</button>`;
}

export function updateCount() {
  const units = [...cart.values()].reduce((sum, item) => sum + item.qty, 0);
  document.querySelectorAll('#basket b, .units').forEach((el) => (el.textContent = units));
}

export function changeQuantity(product, delta) {
  if (!product) return;
  const id = product.product_id;
  if (!cart.has(id) && cart.size >= 150) {
    alert('Basket limit is 150 different products.');
    return;
  }
  const qty = delta === 0 ? 0 : (cart.get(id)?.qty || 0) + delta;
  if (qty > 0) cart.set(id, { ...product, qty });
  else cart.delete(id);

  try {
    (customerId ? localStorage : sessionStorage).setItem(storageKey, JSON.stringify(Object.fromEntries(cart)));
  } catch {
    console.warn('Changes will only last until this page is closed.');
  }
  updateCount();
  document.querySelectorAll(`[data-step="${id}"]`).forEach((el) => (el.innerHTML = controls(id)));
  return true;
}

function summary(items) {
  const units = items.reduce((sum, item) => sum + item.qty, 0);
  return `
    <aside class="summary">
      <h2>Basket summary</h2>
      <div>Different products <b>${items.length}</b></div>
      <div>Total quantity <b>${units}</b></div>
      <div class="amount">Total <strong>${formatPrice(basketTotal(items))}</strong></div>
      <p>Simulated prices in INR</p>
      <button data-tab="all" class="primary">Continue shopping →</button>
    </aside>`;
}

function shelf(title, cards, grid) {
  if (!cards.length) return '';
  return `<section class="basketRow">
    <div class="row">
      <h2>${title}</h2>
      <button data-shift="-1" aria-label="Previous ${title}">←</button>
      <button data-shift="1" aria-label="Next ${title}">→</button>
    </div>
    ${grid(cards, true)}
  </section>`;
}

export async function showBasket(grid) {
  const content = document.querySelector('#content');
  const items = [...cart.values()];
  if (!items.length) {
    content.innerHTML = `<section class="empty">
      <svg width="62" height="62" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
        <path d="M2 9h20l-3 12H5zM6 9l4-6m8 6-4-6M10 13v4m4-4v4"/>
      </svg>
      <h1>Your basket is empty</h1>
      <p>Add some groceries to see suggestions that go well together.</p>
      <button class="primary" data-tab="all">Start shopping →</button>
    </section>`;
    return;
  }

  const ids = basketIds();
  const key = ids.join(',');
  const layout = document.querySelector('.cartLayout');
  const rows = `<div class="cartItems">${grid(items, false, true)}</div>${summary(items)}`;
  if (layout) {
    layout.innerHTML = rows;
    // Quantities change the bill, but only distinct products change the suggestions.
    if (layout.dataset.ids === key) return;
  } else {
    content.innerHTML = `<h1 class="pageTitle">My basket</h1>
      <div class="cartLayout">${rows}</div><div id="basketPicks"></div>`;
  }
  document.querySelector('.cartLayout').dataset.ids = key;
  const holder = document.querySelector('#basketPicks');
  const picks = document.createElement('div');
  picks.innerHTML = '<div class="skeleton" aria-label="Loading suggestions"></div>';
  holder.replaceChildren(picks);
  try {
    const { paired, similar, discovery = [] } = await getShelves(ids, customerId);
    if (!picks.isConnected) return;
    let html = shelf('Frequently bought together', paired, grid) +
      shelf('Similar picks', similar, grid);
    if (customerId) html += shelf('New to you', discovery, grid);
    if (!html) {
      const alternatives = await getSuggestions(ids);
      if (!picks.isConnected) return;
      html = shelf('Other ideas for your basket', alternatives, grid);
    }
    picks.innerHTML = html;
  } catch {
    if (picks.isConnected) picks.textContent = 'Basket suggestions are unavailable.';
  }
}
