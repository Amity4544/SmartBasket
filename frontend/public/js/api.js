// All FastAPI requests use the same origin as the storefront.
async function request(path, body) {
  const options = body
    ? {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      }
    : {};
  const response = await fetch('/api/v1/' + path, options);
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(
      typeof error.detail === 'string' ? error.detail : 'Request failed (' + response.status + ').'
    );
  }
  return response.json();
}

export const getFilters = () => request('filters');
export const getHomepage = (user) => request('recommendations/' + user);
export const getProduct = (id, user) => request('products/' + id + (user ? '?user_id=' + user : ''));
export const getSuggestions = (ids) => request('basket/recommendations', { product_ids: ids, limit: 12 });

export function searchProducts(filters, offset, limit) {
  const params = new URLSearchParams({ q: filters.query, sort: filters.sort, limit, offset });
  if (filters.department) params.set('department_id', filters.department);
  if (filters.aisle) params.set('aisle_id', filters.aisle);
  return request('products?' + params);
}

export const getOrders = (user, offset, limit) =>
  request(`customers/${user}/orders?offset=${offset}&limit=${limit}`);
export const getCustomerStats = user => request(`customers/${user}/analytics`);
export const getModelStats = () => request('analytics/models');

export const getProfiles = () => request('profiles');
export const getRandom = id => request('profiles/random' + (id ? '?exclude=' + id : ''));
export const getGuest = context => request('profiles/guest', context);
export const getShelves = (ids, user) =>
  request('basket/shelves', { product_ids: ids, user_id: user, limit: 12 });
