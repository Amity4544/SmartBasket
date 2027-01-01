import { demo } from './mode.js';
import { setupNavigation } from './navigation.js';
import { getOrders, getCustomerStats, getModelStats, getShelves } from './api.js';
import { customerId } from './customer.js';

const modal = document.querySelector('#insights');
const body = document.querySelector('#insightBody');
const pageSize = 5;
const number = value => Number(value).toLocaleString('en-IN');
const percent = value => (100 * value).toFixed(2) + '%';
const escape = text => String(text).replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;');
let version = 0;

function tiles(rows) {
  return '<div class="statTiles">' + rows.map(([label, value]) =>
    `<div><span>${label}</span><strong>${value}</strong></div>`
  ).join('') + '</div>';
}

function bars(rows, max) {
  return rows.map(([label, value, display]) => `
    <div class="statBar">
      <span>${escape(label)}</span>
      <meter aria-label="${escape(label).replaceAll('"', '&quot;')}" min="0" max="${max}" value="${value}"></meter>
      <b>${display}</b>
    </div>`).join('');
}

// The existing product dialog handles details, related products and adding to the basket.
function orderRow(order, index) {
  const items = order.items.map(item => `
    <button data-product="${Number(item.product_id)}">
      ${escape(item.product_name)} <span aria-hidden="true">→</span>
    </button>`).join('');
  return `<details class="orderRow" ${index === 0 ? 'open' : ''}>
    <summary>Order #${order.order_id} · ${order.item_count} ${order.item_count === 1 ? 'item' : 'items'}</summary>
    ${items}
  </details>`;
}

async function historyView(offset) {
  const [orders, stats] = await Promise.all([
    getOrders(customerId, offset, pageSize), getCustomerStats(customerId)
  ]);
  const { customer, departments, repeat_share } = stats;
  const total = customer.total_orders;
  const end = offset + orders.length;
  const counts = departments.map(d => [d.department, d.purchases, number(d.purchases)]);
  const max = Math.max(1, ...departments.map(d => d.purchases));

  return `<p>Customer ${customerId} · ${demo ? 'Simulated purchase history' : 'Recorded purchase history'}</p>
    ${tiles([
      ['Orders', number(total)], ['Distinct products', number(customer.distinct_products)],
      ['Items per order', customer.avg_basket_size.toFixed(1)], ['Repeat purchases', percent(repeat_share)]
    ])}
    ${counts.length ? `<h3>Top departments by items purchased</h3>${bars(counts, max)}` : ''}
    <h3>Past orders</h3>
    <p>Newest first. Select an item to see details or buy it again. Demo basket changes stay separate.</p>
    ${orders.map(orderRow).join('') || '<p>No orders found.</p>'}
    <div class="orderPages">
      <button data-offset="${offset - pageSize}" ${offset === 0 ? 'disabled' : ''}>← Newer</button>
      <span>${orders.length ? offset + 1 : 0}–${end} of ${total}</span>
      <button data-offset="${end}" ${end >= total || !orders.length ? 'disabled' : ''}>Older →</button>
    </div>`;
}

async function showOrders(offset = 0) {
  if (!customerId) return;
  const ticket = ++version;
  document.querySelector('#insightTitle').textContent = 'My orders';
  body.innerHTML = '<p role="status">Loading…</p>';
  if (!modal.open) modal.showModal();
  modal.scrollTop = 0;
  try {
    const html = await historyView(offset);
    if (ticket === version && modal.open) body.innerHTML = html;
  } catch {
    if (ticket !== version || !modal.open) return;
    body.innerHTML = '<p>Unable to load orders.</p><button>Try again</button>';
    body.querySelector('button').onclick = () => showOrders(offset);
  }
}

async function analytics() {
  const results = document.querySelector('#results');
  document.querySelector('#back').href = '/' + location.search;
  try {
    const test = (await getModelStats()).test_metrics[0];
    const cards = [
      ['Hit rate@10', percent(test.hit10), 'Customers with at least one match in their next order.'],
      ['Catalogue coverage', percent(test.catalogue_coverage), 'Products appearing in at least one shopper’s top 10.'],
      ['Repeat recall@10', percent(test.repeat10), 'Average share of repeat purchases found in the top 10.'],
      ['Recall@10', percent(test.recall10), 'Average share of the next order found in the top 10.'],
      ['NDCG@10', test.ndcg10.toFixed(4), 'Ranking score from 0 to 1. Earlier matches earn more credit.']
    ];
    results.innerHTML = `<p>Top 10 from a catalogue of 49,688 products · ${test.customers.toLocaleString('en-US')} customers</p>
      <div class="statTiles">${cards.map(([name, value, text]) =>
        `<div><b>${name}</b><strong>${value}</strong><span>${text}</span></div>`).join('')}</div>
      <p>${demo ? 'Demo shelves use simulated purchases and product relationships. ' : ''}Offline test · ${escape(test.method)} · Repeat recall covers ${test.repeat_customers.toLocaleString('en-US')} customers with repeat purchases.</p>`;
  } catch {
    results.textContent = 'Final test results unavailable. Check the model reports and reload.';
  }
}

async function sample() {
  const ticket = ++version;
  const output = document.querySelector('#example');
  const ids = document.querySelector('#sample').value.split(',').map(Number);
  output.textContent = 'Loading suggestions…';
  try {
    const { paired } = await getShelves(ids, null);
    if (ticket === version) output.innerHTML = paired.slice(0, 3).map(p =>
      `<div>${escape(p.product_name)}</div>`).join('') || 'No matching products.';
  } catch {
    if (ticket === version) output.textContent = 'Suggestions unavailable.';
  }
}

if (modal) {
  document.querySelector('#ordersButton').onclick = () => showOrders();
  document.querySelector('#closeInsights').onclick = () => modal.close();
  body.addEventListener('click', event => {
    const button = event.target.closest('button[data-offset]');
    if (button && !button.disabled) showOrders(Number(button.dataset.offset));
  });
} else {
  setupNavigation();
  analytics();
  document.querySelector('#sample').onchange = sample;
  sample();
}
