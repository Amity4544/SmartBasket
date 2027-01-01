import { highlight } from './navigation.js';
import { guestContext } from './session.js';
import { basketIds } from './basket.js';
import { getHomepage, getGuest, getSuggestions } from './api.js';
import { customerId } from './customer.js';
import { grid } from './products.js';

const titles = {
  all: 'Home',
  personalized: 'For you',
  discovery: 'New to you',
  buy_again: 'Buy again',
  last_order: 'Last order',
  basket: 'Based on your basket',
  viewed: 'Inspired by your views',
  category: 'Popular in your category',
  popular: 'Popular',
};
let sections;
let request = 0;
let activeTab = 'all';

export async function refreshGuest() {
  if (customerId || location.pathname === '/basket') return;
  await loadRecommendations();
  if (document.querySelector('#filterBar').hidden) {
    renderHome(sections?.[activeTab]?.length ? activeTab : 'all');
  }
}
let failure = '';

export async function loadRecommendations() {
  const ticket = ++request;
  try {
    if (!customerId) {
      document.querySelector('#hero h1').textContent = 'Fresh picks to get started.';
      document.querySelector('#hero p').textContent = 'Explore products to get ideas based on this visit.';
      const ids = basketIds();
      const [guest, basket] = await Promise.all([
        getGuest(guestContext(ids)), ids.length ? getSuggestions(ids).catch(() => []) : []
      ]);
      if (ticket !== request) return;
      const used = new Set(ids);
      sections = {};
      for (const [key, rows] of Object.entries({ basket, ...guest })) {
        sections[key] = rows.filter(item => {
          if (used.has(item.product_id)) return false;
          used.add(item.product_id);
          return true;
        });
      }
    } else {
      sections = (await getHomepage(customerId)).sections;
    }
    failure = '';
    document.querySelector('#discover').hidden = !sections.discovery?.length;
  } catch (error) {
    if (ticket !== request) return;
    failure = error.message + ' Try switching to customer 1 or reloading.';
  }
}

export function renderHome(tab = 'all') {
  activeTab = tab;
  const hero = document.querySelector('#hero');
  highlight(tab === 'all' ? 'home' : tab);
  const content = document.querySelector('#content');
  hero.hidden = tab !== 'all';

  if (!sections) {
    content.textContent = failure || 'Loading groceries…';
    return;
  }

  // Preserve the server's product order and omit empty shelves.
  const keys = Object.keys(titles).filter((key) => sections[key]?.length);
  const all = tab === 'all';
  content.innerHTML =
    (all ? keys : keys.filter(key => key === tab))
      .map((key) => {
        const more = all ? `<button data-tab="${key}">View all →</button>` : '';
        return `<div class="row"><h2>${titles[key]}</h2>${more}</div>` + grid(sections[key], all);
      })
      .join('') || '<p>No recommendations available for this section yet.</p><button data-tab="all">Return home</button>';
}
