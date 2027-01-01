// Simulated INR prices per listed item. The catalogue has no transaction prices.
const rupees = new Intl.NumberFormat('en-IN', {
  style: 'currency', currency: 'INR', maximumFractionDigits: 0
});
export const formatPrice = amount => rupees.format(amount);

const departmentBase = {
  alcohol: 750, babies: 250, bakery: 75, beverages: 80, breakfast: 180, bulk: 175,
  'canned goods': 120, 'dairy eggs': 110, deli: 180, 'dry goods pasta': 130,
  frozen: 200, household: 180, international: 160, 'meat seafood': 330,
  pantry: 135, 'personal care': 200, pets: 230, produce: 55, snacks: 70
};

// Typical pack prices. Aisles without a special rate use their department.
const aisleBase = {
  'beers coolers': 155, spirits: 1150, 'specialty wines champagnes': 1450,
  'diapers wipes': 400, bread: 50, 'buns rolls': 55, 'bakery desserts': 160,
  coffee: 260, tea: 150, 'soft drinks': 45, 'water seltzer sparkling water': 35,
  'juice nectars': 105, cereal: 230, granola: 285, 'breakfast bars pastries': 75,
  milk: 65, eggs: 85, butter: 125, cream: 90, yogurt: 60, 'soy lactosefree': 160,
  'packaged cheese': 170, 'specialty cheeses': 295, 'lunch meat': 235,
  'instant foods': 55, 'frozen pizza': 265, 'frozen meat seafood': 350,
  'ice cream ice': 125, laundry: 280, 'dish detergents': 120, 'paper goods': 115,
  'packaged poultry': 225, 'poultry counter': 225, 'seafood counter': 420,
  'oils vinegars': 210, 'spices seasonings': 85, 'honeys syrups nectars': 235,
  'oral hygiene': 100, soap: 55, 'vitamins supplements': 380,
  'fresh herbs': 25, 'fresh vegetables': 45, 'fresh fruits': 65,
  'chips pretzels': 40, 'mint gum': 25, 'cookies cakes': 60, 'popcorn jerky': 80,
  'nuts seeds dried fruit': 240, 'trail mix snack mix': 175
};

// Keep name matches inside their category, so banana yogurt isn't priced as fruit.
function basePrice(name, aisle, department) {
  if (department === 'produce') {
    if (/\bbananas?\b/.test(name)) return /bag|bunch|bananas/.test(name) ? 60 : 10;
    if (/\b(limes?|lemons?)\b/.test(name)) return 12;
    if (/avocado/.test(name)) return 115;
    if (/berr(y|ies)/.test(name)) return 155;
    if (/spinach/.test(name)) return 45;
  }
  if (aisle === 'yogurt' && /greek|strained/.test(name)) return 120;
  if (aisle === 'spreads' && /peanut butter/.test(name)) return 250;
  if (aisle === 'oils vinegars' && /olive oil/.test(name)) return 650;
  if (aisle === 'popcorn jerky' && /jerky/.test(name)) return 240;
  if (aisle === 'baby food formula' && /infant formula/.test(name)) return 650;
  return aisleBase[aisle] ?? departmentBase[department] ?? 100;
}

// Only explicit packs count. A 500 ml bottle or a 12 oz bag is still one item.
function packFactor(name, department) {
  // These base prices already represent a retail box or pack.
  if (['personal care', 'household', 'babies', 'pets'].includes(department)) return 1;

  const pack = name.match(/\bpack of (\d{1,2})\b|\b(\d{1,2})[ -]*(?:packs?|pk)\b/);
  if (!pack) return /\bmulti[ -]?pack\b/.test(name) ? 3 : 1;
  const count = Number(pack[1] || pack[2]);
  return count > 1 ? count * 0.9 : 1;
}

export function unitPrice(product) {
  const name = (product.product_name || '').trim().toLowerCase();
  const aisle = (product.aisle || '').trim().toLowerCase();
  const department = (product.department || '').trim().toLowerCase();
  const base = basePrice(name, aisle, department);

  // Stable ±4% variation between products, independent of the customer.
  const variation = 1 + ((Number(product.product_id) % 9) - 4) / 100;
  const premium = /\borganic\b/.test(name) ? 1.2 : /\bpremium\b/.test(name) ? 1.1 : 1;
  const amount = base * variation * premium * packFactor(name, department);
  return Math.max(1, Math.round(amount));
}

export function basketTotal(items) {
  return items.reduce((total, item) => total + unitPrice(item) * item.qty, 0);
}
