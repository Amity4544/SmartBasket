// Guest preferences stay in this browser tab, including across refreshes.
const key = 'smartbasket.guest.preferences';
let preferences = { viewed: [], department: null };
try {
  const saved = JSON.parse(sessionStorage.getItem(key));
  if (Array.isArray(saved?.viewed)) {
    preferences.viewed = saved.viewed.filter(id => Number.isInteger(id) && id > 0).slice(0, 8);
    if (Number.isInteger(saved.department) && saved.department > 0) preferences.department = saved.department;
  }
} catch { /* Storage is optional. */ }

function save() {
  try { sessionStorage.setItem(key, JSON.stringify(preferences)); } catch { /* In-memory only. */ }
}

export function rememberProduct(id) {
  preferences.viewed = [id, ...preferences.viewed.filter(value => value !== id)].slice(0, 8);
  save();
}

export function rememberDepartment(id) {
  if (id > 0) {
    preferences.department = id;
    save();
  }
}

export function guestContext(basket) {
  return { ...preferences, basket };
}
