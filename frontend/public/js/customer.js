import { demo } from './mode.js';
import { getProfiles, getRandom } from './api.js';

const requested = Number(new URLSearchParams(location.search).get('customer'));
export const customerId = Number.isSafeInteger(requested) && requested > 0 && requested <= (demo ? 4 : 206209)
  ? requested : null;

export function setupCustomer() {
  const profile = document.querySelector('#profile');
  const menu = document.querySelector('#profileMenu');
  if (demo) {
    menu.querySelector('form')?.remove();
    menu.querySelector('small').textContent = 'FICTIONAL SHOPPERS';
    document.querySelector('#randomButton').textContent = 'Try another demo shopper';
    document.querySelector('#hero p').textContent = 'Demo picks based on simulated purchases.';
  }
  const status = document.querySelector('#profileStatus');
  const switchTo = id => location.assign(id ? '/?customer=' + id : '/');
  document.querySelector('#logo').href = customerId ? '/?customer=' + customerId : '/';
  profile.textContent = customerId ? (demo ? 'Demo shopper ' : 'Customer ') + customerId + ' ▾' : 'Guest ▾';
  document.querySelector('#ordersButton').hidden = !customerId;
  document.querySelector('#guestButton').hidden = !customerId;

  function toggle(open) {
    menu.hidden = !open;
    profile.setAttribute('aria-expanded', String(open));
  }

  profile.onclick = () => toggle(menu.hidden);
  document.addEventListener('click', event => {
    if (!event.target.closest('.profileBox') || event.target.closest('#ordersButton')) toggle(false);
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && !menu.hidden) {
      toggle(false);
      profile.focus();
    }
  });
  document.querySelector('#guestButton').onclick = () => switchTo(null);
  document.querySelector('#randomButton').onclick = async event => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      switchTo((await getRandom(customerId)).user_id);
    } catch {
      status.textContent = 'Could not switch customers. Try again.';
      button.disabled = false;
    }
  };

  // Load the four example shoppers only when the menu is first opened.
  profile.addEventListener('click', async () => {
    const list = document.querySelector('#exampleProfiles');
    if (list.dataset.loaded) return;
    list.dataset.loaded = 'true';
    status.textContent = 'Finding example shoppers…';
    try {
      const profiles = await getProfiles();
      status.textContent = profiles.length ? '' : 'No matching profiles available.';
      for (const item of profiles) {
        const button = document.createElement('button');
        const note = document.createElement('span');
        button.textContent = item.label;
        note.textContent = demo ? item.description : item.description + ' · ID ' + item.user_id;
        button.append(note);
        button.onclick = () => switchTo(item.user_id);
        list.append(button);
      }
    } catch {
      delete list.dataset.loaded;
      status.textContent = 'Profiles unavailable. Reopen to retry.';
    }
  });
}
