import { rememberProduct, rememberDepartment } from './session.js';
import { unitPrice, formatPrice } from './pricing.js';
import { getProduct, getFilters, searchProducts } from './api.js';
import { customerId } from './customer.js';
import { controls, updateCount } from './basket.js';
import { photo, productCredit, categoryIcon } from './images.js';

const panel = document.querySelector('#panel');
const dialog = document.querySelector('dialog');
const products = new Map();
export const findProduct = (id) => products.get(id);

const esc = (value) =>
  String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');

function priceTag(product, inBasket = false) {
  const price = unitPrice(product);
  const label = inBasket ? `${product.qty} × ${formatPrice(price)}` : 'Demo price';
  const amount = inBasket ? price * product.qty : price;
  return `<div class="priceTag"><strong>${formatPrice(amount)}</strong><small>${label}</small></div>`;
}

function card(p, inBasket = false) {
  const id = p.product_id;
  products.set(id, p);
  if (inBasket) return `
    <article class="cartItem">
      <button class="cartName" data-product="${id}">
        ${photo(p)}<span>${esc(p.product_name)}</span>
      </button>
      <div class="step" data-step="${id}">${controls(id)}</div>
      ${priceTag(p, true)}
      <button class="remove" data-remove="${id}" aria-label="Remove ${esc(p.product_name)}">Remove</button>
    </article>`;
  return `
    <article>
      <button class="product" data-product="${id}">
        ${photo(p)}
        <span class="tag">${esc(p.aisle)}</span>
        <span class="cardTitle">${esc(p.product_name)}</span>
      </button>
      <p>${esc(p.reason || p.department)}</p>
      ${priceTag(p, inBasket)}
      <div class="step" data-step="${id}">${controls(id)}</div>
    </article>`;
}

export function grid(items, shelf = false, inBasket = false) {
  return `<div class="grid${shelf ? ' shelf' : ''}">${items.map(item => card(item, inBasket)).join('')}</div>`;
}

// Keep product navigation inside the dialog, including the shopper's selected shelf.
const trail = [];

function showProduct(entry) {
  const { data, group, offset } = entry;
  const p = data.product;
  const id = p.product_id;
  products.set(id, p);
  const options = [
    ['Similar products', data.similar_products],
    ['Frequently bought together', data.associations],
    ['Other options', data.alternatives],
  ].filter(([, items]) => items?.length);
  const history =
    p.purchases > 0 ? 'Purchased ' + p.purchases + (p.purchases === 1 ? ' time' : ' times') : '';
  const tabs = options
    .map(
      ([name, items], i) =>
        `<button data-group="${i}" aria-pressed="${group === i}">${name} <span>${items.length}</span></button>`
    )
    .join('');
  const related = options.length ? `
    <div class="switcher">
      <div class="groups">${tabs}</div>
      <div class="arrows">
        <button data-scroll="-1" aria-label="Previous products">←</button>
        <button data-scroll="1" aria-label="Next products">→</button>
      </div>
    </div>
    <div class="grid shelf related" aria-label="${options[group][0]}">
      ${options[group][1].map(item => card(item)).join('')}
    </div>` : '';

  panel.innerHTML = `
    <div class="detailBar">
      ${trail.length > 1 ? '<button data-return>← Back</button>' : '<small>PRODUCT DETAILS</small>'}
      <button data-basket>Basket · <span class="units"></span> →</button>
    </div>
    <section class="focusItem">
      ${photo(p)}
      <div>
        <span class="tag">${esc(p.department)} · ${esc(p.aisle)}</span>
        <h2>${esc(p.product_name)}</h2>
        ${history ? '<p>' + history + '</p>' : ''}
        ${priceTag(p)}
        <div class="step" data-step="${id}">${controls(id)}</div>
        ${productCredit(id)}
      </div>
    </section>
    ${related}`;
  updateCount();
  dialog.scrollTop = 0;
  const shelf = panel.querySelector('.related');
  if (!shelf) return;
  const [prev, next] = panel.querySelectorAll('[data-scroll]');
  function sync() {
    entry.offset = shelf.scrollLeft;
    prev.disabled = shelf.scrollLeft < 1;
    next.disabled = shelf.scrollLeft + shelf.clientWidth >= shelf.scrollWidth - 1;
  }
  shelf.scrollLeft = offset;
  shelf.onscroll = sync;
  sync();
}

export async function details(id, openPanel) {
  if (!dialog.open || dialog.dataset.type !== 'product') trail.length = 0;
  const current = openPanel('<p role="status">Loading product…</p>', 'product');
  try {
    const data = await getProduct(id, customerId);
    if (!current()) return;
    if (!customerId) rememberProduct(id);
    trail.push({ data, group: 0, offset: 0 });
    showProduct(trail.at(-1));
  } catch (err) {
    if (current()) panel.textContent = err.message;
  }
}

export function setupDetails(basket) {
  dialog.addEventListener('close', () => {
    trail.length = 0;
  });
  panel.addEventListener('click', (e) => {
    const btn = e.target.closest('button');
    if (!btn || dialog.dataset.type !== 'product') return;
    const entry = trail.at(-1);
    if (btn.hasAttribute('data-return')) {
      trail.pop();
      showProduct(trail.at(-1));
    } else if (btn.hasAttribute('data-basket')) {
      basket();
    } else if (btn.dataset.group !== undefined) {
      entry.group = Number(btn.dataset.group);
      entry.offset = 0;
      showProduct(entry);
      panel.querySelector('[aria-pressed=true]').focus({ preventScroll: true });
    } else if (btn.dataset.scroll) {
      const shelf = panel.querySelector('.related');
      const stride = shelf.firstElementChild.offsetWidth + parseFloat(getComputedStyle(shelf).gap);
      shelf.scrollBy({
        left: Number(btn.dataset.scroll) * stride * Math.max(1, Math.round(shelf.clientWidth / stride)),
        behavior: 'smooth',
      });
    }
  });
  window.addEventListener('resize', () => panel.querySelector('.related')?.onscroll?.());
}

// Catalogue filters and pagination share a single submitted search.
const form = document.querySelector('#search');
const input = document.querySelector('#searchInput');
const department = document.querySelector('#department');
const aisle = document.querySelector('#aisle');
const sort = document.querySelector('#sortBy');
const filters = document.querySelector('#filterBar');
const content = document.querySelector('#content');
const pageSize = 20;
let categories = [];
let submitted = null;
let offset = 0;
let requestId = 0;

// Ordered by department appearances in the SmartBasket homepage audit.
const departments = [
  ['produce', 'Produce', 'apple'], ['dairy eggs', 'Dairy & Eggs', 'milk'],
  ['beverages', 'Beverages', 'juice'], ['snacks', 'Snacks', 'popcorn'],
  ['frozen', 'Frozen', 'frozen'], ['pantry', 'Pantry', 'jar'],
  ['bakery', 'Bakery', 'bread'], ['deli', 'Deli', 'cheese'],
  ['canned goods', 'Canned Goods', 'tin'], ['household', 'Household', 'clean'],
  ['dry goods pasta', 'Pasta & Grains', 'pasta'], ['meat seafood', 'Meat & Fish', 'fish'],
  ['breakfast', 'Breakfast', 'cereal'], ['personal care', 'Personal Care', 'soap'],
  ['babies', 'Baby Care', 'baby'], ['alcohol', 'Alcohol', 'wine'],
  ['international', 'International', 'sauce'], ['pets', 'Pets', 'pet'],
  ['other', 'Other', 'basket'], ['bulk', 'Bulk', 'pantry']
];
const picker = document.querySelector('#departments');
const track = document.querySelector('#categoryGrid');
const labels = new Map();

function markDepartment() {
  for (const button of picker.querySelectorAll('[data-dept]')) {
    button.setAttribute('aria-pressed', String(button.dataset.dept === department.value));
  }
}

function setupCategories(search) {
  const ids = new Map(categories.map(row => [row.department.trim().toLowerCase(), String(row.department_id)]));
  const extra = document.querySelector('#uncategorized');
  if (ids.has('missing')) {
    extra.dataset.dept = ids.get('missing');
    labels.set(extra.dataset.dept, 'Uncategorized');
    extra.hidden = false;
  }

  for (const [name, label, icon] of departments) {
    const id = ids.get(name);
    if (!id) continue;
    const button = document.createElement('button');
    button.dataset.dept = id;
    button.innerHTML = `<span aria-hidden="true">${categoryIcon(icon)}</span>${label}`;
    button.title = titleCase(name);
    labels.set(id, label);
    track.append(button);
  }
  picker.hidden = !track.childElementCount;
  markDepartment();

  picker.onclick = event => {
    const button = event.target.closest('button');
    if (!button) return;
    if (button.dataset.slide) {
      track.scrollBy({ left: Number(button.dataset.slide) * track.clientWidth * 0.85, behavior: 'smooth' });
      return;
    }
    department.value = button.dataset.dept;
    input.value = '';
    sort.value = 'popular';
    updateAisles();
    markDepartment();
    search();
  };
}

function updateAisles() {
  aisle.replaceChildren(new Option('All Aisles', ''));
  aisle.disabled = !department.value;
  for (const row of categories) {
    if (row.department_id === Number(department.value)) {
      aisle.add(new Option(titleCase(row.aisle), row.aisle_id));
    }
  }
}

function titleCase(name) {
  return name.replace(/\b\w/g, (letter) => letter.toUpperCase());
}

export function resetSearch() {
  ++requestId;
  submitted = null;
  form.reset();
  department.value = '';
  markDepartment();
  sort.value = 'popular';
  updateAisles();
  filters.hidden = true;
}

async function loadPage(append = false) {
  const ticket = ++requestId;
  const query = submitted;
  const button = document.querySelector('#loadMore');
  if (!append) {
    content.innerHTML = '<div class="skeleton" aria-label="Finding products"></div>';
  } else if (button) {
    button.disabled = true;
    button.textContent = 'Loading…';
  }

  try {
    const items = await searchProducts(query, offset, pageSize);
    if (ticket !== requestId) return;
    if (!append) {
      if (!items.length) {
        content.innerHTML =
          '<div class="row"><h2>No products found</h2></div><p>Try a different keyword or category.</p>';
        return;
      }
      content.innerHTML = `<div class="row"><h2>${esc(query.heading)}</h2>
        <span id="resultCount"></span></div><div class="grid" id="searchResults"></div>`;
    }
    button?.remove();
    document.querySelector('#searchResults').insertAdjacentHTML('beforeend', items.map(item => card(item)).join(''));
    offset += items.length;
    document.querySelector('#resultCount').textContent = offset + ' products shown';
    if (items.length === pageSize) {
      const more = document.createElement('button');
      more.id = 'loadMore';
      more.textContent = 'Load more products';
      more.onclick = () => loadPage(true);
      content.append(more);
    }
  } catch (error) {
    if (ticket !== requestId) return;
    if (append && button) {
      button.disabled = false;
      button.textContent = 'Retry loading products';
    } else content.textContent = error.message;
  }
}

export async function setupSearch(home, onSearch) {
  function search() {
    const query = input.value.trim();
    if (!query && !department.value) return home();
    if (!customerId) rememberDepartment(Number(department.value));
    const label = labels.get(department.value);
    const heading = aisle.value ? aisle.selectedOptions[0].text : label;
    submitted = {
      query,
      department: department.value,
      aisle: aisle.value,
      sort: sort.value,
      heading: query ? 'Results for “' + query + '”' + (label ? ' in ' + label : '') : heading,
    };
    offset = 0;
    filters.hidden = false;
    document.querySelector('#hero').hidden = true;
    onSearch();
    loadPage();
  }

  form.onsubmit = (event) => {
    event.preventDefault();
    search();
  };
  aisle.onchange = search;
  sort.onchange = search;
  document.querySelector('#clearFilters').onclick = () => home();
  try {
    categories = await getFilters();
    setupCategories(search);
  } catch (error) {
    console.warn('Categories unavailable. Keyword search still works.', error);
  }
}
