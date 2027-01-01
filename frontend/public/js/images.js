let photos = {};

export async function loadPhotos() {
  try {
    const response = await fetch('/images/smartbasket-images.json', { cache: 'no-cache' });
    photos = response.ok ? (await response.json()) || {} : {};
  } catch {
    photos = {}; // The store still works without a photo manifest.
  }
}

const esc = (value) =>
  String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');
const link = (url) => (/^https?:\/\//i.test(url) ? esc(url) : '#');

function credit(o) {
  if (!o) return '';
  return `<p>Representative photo · <a target="_blank" rel="noopener" href="${link(o.source)}">${esc(o.title)}</a>
    · ${esc(o.credit)} · ${o.license_url ? '<a target="_blank" rel="noopener" href="' + link(o.license_url) + '">' + esc(o.license) + '</a>' : esc(o.license)}</p>`;
}

export function productCredit(id) {
  const entry = photos[id];
  return entry ? `<details><summary>Photo credit</summary>${credit(entry)}</details>` : '';
}

export function creditsPage() {
  const unique = new Map(Object.values(photos).map((o) => [o.source, o]));
  return (
    '<h2>Photo credits</h2>' + ([...unique.values()].map(credit).join('') || 'Using category illustrations.')
  );
}

// SmartBasket illustration fallback. Rules run on name, then aisle, then department.
const artRules = [
  [/ice cream|gelato|sorbet/, 'ice'],
  [/yogurt|yoghurt|kefir/, 'yogurt'],
  [/cheese crackers?|cheddar baked snack|tortilla chips?/, 'snack'],
  [/cream cheese|cheese|cheddar|mozzarella|parmesan|feta/, 'cheese'],
  [/butter|hummus|salsa|spread|jam\b|preserve|dips?\b/, 'jar'],
  [/cereal|granola|oatmeal|cheerios|toast crunch|breakfast/, 'cereal'],
  [/popcorn/, 'popcorn'],
  [/pistachio|almonds\b|mixed nuts|cashews?/, 'nuts'],
  [/cookies?|biscuits?/, 'cookie'],
  [/chips?|crackers?|pretzel|popcorn|trail mix|snack|nuts\b|candy|jerky/, 'snack'],
  [/cola|\bsoda\b|soft drink|ginger ale|energy drink/, 'soda'],
  [/milk|half (&|and) half|cream\b|dairy eggs/, 'milk'],
  [/water|seltzer/, 'water'],
  [/juice|lemonade|smoothie|beverages/, 'juice'],
  [/coffee|tea\b|espresso|cocoa/, 'coffee'],
  [/wine|beer|alcohol|spirits/, 'wine'],
  [/eggs?\b/, 'eggs'],
  [/bread|buns?\b|bakery|bagel|muffin|tortilla/, 'bread'],
  [/avocado oil|olive oil|coconut oil/, 'sauce'],
  [/avocado/, 'avocado'],
  [/bananas?\b/, 'banana'],
  [/apples?\b|honeycrisp/, 'apple'],
  [/limes?\b/, 'lime'],
  [/lemons?/, 'lemon'],
  [/orange|citrus|grapefruit|clementine/, 'citrus'],
  [/strawberr/, 'strawberry'],
  [/berries|berry|grapes?/, 'berry'],
  [/tomatoes?|tomato/, 'tomato'],
  [/carrot/, 'carrot'],
  [/broccoli|cauliflower/, 'broccoli'],
  [/fresh fruits?|packaged vegetables fruits/, 'fruit'],
  [/spinach|salad|lettuce|kale|herbs?|arugula|vegetable|produce/, 'greens'],
  [/fruit/, 'fruit'],
  [/seafood|fish|salmon|tuna|shrimp/, 'fish'],
  [/meat|beef|chicken|pork|turkey|poultry|deli|hot dogs/, 'meat'],
  [/pasta|spaghetti|noodle|rice|grains/, 'pasta'],
  [/sauce|vinegar|oil|ketchup|dressing|condiment/, 'sauce'],
  [/canned|soup|beans?\b/, 'tin'],
  [/frozen/, 'frozen'],
  [/dog food|cat food|pets?/, 'pet'],
  [/paper towel|toilet paper|tissues/, 'paper'],
  [/clean|detergent|laundry|household/, 'clean'],
  [/shampoo|soap|lotion|personal care|babies|body wash/, 'soap'],
  [/pantry|baking|flour|sugar|spice|dry goods|bulk/, 'pantry'],
];
const artId = (product) => {
  for (const value of [product.product_name, product.aisle, product.department]) {
    const match = artRules.find(([rx]) => rx.test(String(value || '').toLowerCase()));
    if (match) return match[1];
  }
  return 'basket';
};

// All shapes use fixed local colours and coordinates. No catalogue strings enter SVG markup.
const illustrations = (() => {
  const path = (d, c) => `<path d="${d}" fill="#${c}"/>`;
  const line = (d, c, w = 3) =>
    `<path d="${d}" fill="none" stroke="#${c}" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round"/>`;
  const dot = (x, y, r, c) => `<circle cx="${x}" cy="${y}" r="${r}" fill="#${c}"/>`;
  const rect = (x, y, w, h, r, c) =>
    `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${r}" fill="#${c}"/>`;
  const leaf = path('M61 33Q62 11 86 16Q83 36 61 33', '438359') + line('M60 35l16-13', '246446', 2);
  const shine = line('M45 42Q39 44 38 51', 'fff3d9', 4);
  const drop = path('M60 46Q40 69 60 71Q80 69 60 46', 'ffffff');
  const label =
    dot(60, 57, 13, 'fff6d9') +
    path('M53 64Q47 49 68 49Q70 65 53 64', '5f965c') +
    line('M51 66l13-13', '286345', 2);
  const can = (c, d) =>
    rect(38, 18, 44, 72, 11, c) +
    path('M69 18Q88 59 65 89H77L82 82V25Z', d) +
    rect(39, 16, 42, 5, 2, '9aaeb0') +
    rect(39, 86, 42, 5, 2, '9aaeb0') +
    line('M45 28v11', 'ffffff', 3);
  const carton = (c, d) =>
    path('M34 36L46 18H76L87 36V90H34Z', c) +
    path('M34 36L46 18H76L67 36Z', 'fffdf4') +
    path('M67 36L76 18L87 36V90H67Z', d) +
    rect(45, 12, 32, 7, 2, d) +
    path('M34 73Q51 66 67 78V90H34Z', 'fffdf4');
  const bottle = (c, d) =>
    rect(50, 14, 20, 12, 3, d) +
    path('M51 25H69V32Q70 36 78 42V83Q78 90 70 90H50Q42 90 42 83V42Q50 36 51 32Z', c) +
    path('M69 33L78 42V84Q78 90 70 90H64Q72 84 69 33', d) +
    line('M49 44v27', 'ffffff', 3);
  const bag = (c, d) =>
    path('M31 20H89Q82 53 89 88H31Q38 53 31 20', c) +
    path('M78 20H89Q82 53 89 88H71Q85 56 78 20', d) +
    rect(30, 19, 60, 7, 2, d) +
    rect(30, 83, 60, 7, 2, d);
  const cup = (c, d) =>
    path('M30 38H90L82 84Q82 89 75 89H45Q38 89 38 84Z', c) +
    path('M75 39H90L82 84Q81 89 74 89H66Z', d) +
    rect(26, 32, 68, 10, 5, d) +
    line('M32 35h41', 'ffffff', 2);
  const berries = Array.from({ length: 4 }, (_, i) =>
    Array.from(
      { length: 4 - i },
      (_, j) =>
        dot(38 + j * 15 + i * 7.5, 40 + i * 13, 10, ['654474', '9060a5', '694e92'][(i + j) % 3]) +
        dot(35 + j * 15 + i * 7.5, 37 + i * 13, 2, 'e5bbd8')
    ).join('')
  ).join('');
  const flake = line(
    'M60 20V86M31 36L89 70M31 70L89 36M51 26L60 35L69 26M51 80L60 71L69 80M32 47L44 44L41 32M79 74L76 62L88 59M32 59L44 62L41 74M79 32L76 44L88 47',
    '4999b4',
    5
  );
  const basket =
    path('M20 45H100L89 87H31Z', '288264') +
    line('M35 44L53 20M85 44L67 20', '185744', 6) +
    rect(17, 42, 86, 9, 4, '13583e') +
    line('M42 60L45 76M60 60V76M78 60L75 76', 'cbebbf', 5);
  const art = {
    basket,
    frozen: flake,
    baby: dot(60, 55, 34, "ffd69e") + dot(48, 52, 3, "533822") + dot(72, 52, 3, "533822") +
      line("M48 28Q60 10 68 23Q72 30 61 32", "945832", 5) + dot(60, 71, 12, "54ada0") +
      dot(60, 75, 7, "faf8eb") + dot(60, 75, 4, "54ada0"),
    soda:
      can('e35a49', 'b83632') + path('M38 60Q49 43 61 49Q76 57 82 42V52Q76 65 60 58Q49 53 38 69', 'fff6df'),
    water: bottle('9edbe1', '408aaa') + rect(42, 48, 36, 29, 1, '3d9bba') + drop,
    juice: carton('f3af37', 'd87325') + dot(50, 56, 11, 'fff3cb') + dot(50, 56, 8, 'f48823'),
    milk: carton('81c6e1', '337eac') + path('M50 43Q31 66 50 67Q69 66 50 43', 'ffffff'),
    yogurt:
      cup('e8dfff', '8863ae') +
      dot(56, 64, 9, '594688') +
      dot(67, 68, 7, 'b44777') +
      path('M60 58Q60 47 75 51Q68 59 60 58', '488655'),
    cereal:
      rect(31, 15, 57, 75, 3, 'f4ba47') +
      rect(77, 15, 11, 75, 2, 'db8028') +
      rect(37, 23, 34, 9, 4, 'e56640') +
      [
        [43, 55],
        [53, 48],
        [65, 54],
        [54, 57],
        [65, 42],
      ]
        .map(([x, y]) => dot(x, y, 6, 'c77c26') + dot(x, y, 2, 'ffe9b2'))
        .join('') +
      path('M34 58H75Q71 79 55 79Q39 79 34 58', 'fdf8e5') +
      line('M36 61H73', '498fa2'),
    popcorn:
      [
        [37, 37],
        [47, 27],
        [58, 33],
        [61, 21],
        [74, 29],
        [84, 38],
        [48, 41],
        [67, 42],
      ]
        .map(
          ([x, y]) =>
            dot(x, y, 10, 'f1bd52') + dot(x - 2, y - 2, 8, 'ffebad') + dot(x - 5, y - 4, 4, 'fff7dc')
        )
        .join('') +
      path('M28 40H92L82 91H38Z', 'e85b43') +
      path('M38 40H47L52 91H45ZM56 40H64V91H56ZM73 40H82L75 91H68Z', 'fff7df') +
      rect(26, 38, 68, 6, 3, 'b94234'),
    snack:
      bag('f2ad43', 'd16b33') +
      dot(60, 54, 20, 'fff3bc') +
      path('M43 62L52 40L69 59Z', 'ec9041') +
      path('M55 60L72 46L74 66Z', 'ffc037'),
    jar:
      rect(33, 32, 54, 57, 10, 'bc6b32') +
      rect(34, 21, 52, 13, 4, '307258') +
      rect(33, 45, 54, 32, 3, 'ffdda3') +
      label,
    sauce: bottle('db6443', '983b2c') + label,
    wine: bottle('477658', '283f3a') + rect(42, 48, 36, 24, 2, 'f9e6bb'),
    tin: can('e8b04d', 'ce772b') + label,
    pantry: bag('debc86', 'bf925a') + label,
    coffee:
      line('M81 48Q107 46 92 66L78 70', '236d60', 7) +
      path('M28 40H82V69Q82 88 55 88Q28 88 28 69Z', '388977') +
      rect(27, 38, 56, 7, 4, '613c2b') +
      line('M46 30Q39 25 47 16M62 30Q55 25 63 16', 'bf9770', 4),
    cheese:
      path('M22 53L64 24L96 42V78L22 86Z', 'f4b837') +
      path('M22 53L64 24L96 42Z', 'ffe292') +
      dot(40, 68, 6, 'dc8525') +
      dot(62, 59, 5, 'dc8525') +
      dot(80, 69, 8, 'dc8525'),
    avocado:
      path('M59 13C39 13 23 55 28 71C36 101 86 97 92 69C96 53 78 13 59 13', '28724c') +
      path('M59 19C44 19 29 55 34 70C43 93 80 91 86 67C89 54 73 19 59 19', 'bddd73') +
      dot(60, 63, 17, '8a4a29') +
      dot(55, 58, 7, 'bb7842'),
    apple:
      path('M60 36C20 10 17 71 43 87Q50 91 60 86Q72 92 80 86C104 55 94 15 60 36', 'dc5145') +
      line('M60 39L54 18', '764327', 5) +
      leaf +
      shine,
    tomato:
      dot(60, 59, 31, 'eb5340') +
      path('M60 35L43 23L54 36L39 41L59 39L67 48L65 38L82 33L63 33L68 19Z', '347549') +
      shine,
    lime: dot(60, 60, 30, '86b83e') + leaf + shine,
    lemon: dot(60, 60, 30, 'f4d43b') + leaf + shine,
    citrus: dot(60, 60, 30, 'f6b42d') + leaf + shine,
    berry: berries + leaf,
    strawberry:
      path('M60 92C53 92 18 54 30 35Q39 21 60 29Q81 21 90 35C102 54 67 92 60 92', 'e74a49') +
      path('M60 30L42 17L47 29L29 32L51 38L60 48L69 38L91 32L73 29L78 17Z', '3b844b') +
      [
        [40, 46],
        [54, 56],
        [70, 53],
        [81, 45],
        [62, 73],
        [48, 64],
        [74, 62],
      ]
        .map(([x, y]) => dot(x, y, 2, 'ffda86'))
        .join(''),
    nuts:
      [
        [35, 49],
        [57, 38],
        [80, 48],
        [45, 67],
        [69, 67],
      ]
        .map(
          ([x, y]) =>
            dot(x, y, 14, 'c79252') +
            dot(x - 2, y - 2, 11, 'efc48b') +
            line('M' + (x - 5) + ' ' + (y + 5) + 'l10-10', '926336', 3)
        )
        .join('') +
      path('M18 57H102Q96 90 60 90Q24 90 18 57', '3e847b') +
      rect(16, 54, 88, 7, 3, '296760'),
    banana:
      path('M24 47Q70 83 85 22L94 25Q90 87 44 84Q24 81 18 53Z', 'e6a627') +
      path('M23 47Q70 75 85 22L93 25Q74 105 20 53', 'ffe36a') +
      line('M86 22L94 24M19 54L22 49', '754626', 5),
    fruit:
      dot(42, 49, 20, 'e3664c') +
      dot(72, 46, 22, 'f4b139') +
      leaf +
      path('M19 52H101Q94 90 60 90Q26 90 19 52', '449885'),
    greens:
      path('M58 88Q4 64 28 36Q55 29 58 88', '509449') +
      path('M60 87Q20 14 63 15Q95 17 60 87', '89b94c') +
      path('M56 87Q64 26 93 34Q111 65 56 87', '30774b') +
      line('M60 87V34M60 87L33 50M60 87L85 48', 'd0e69f', 3),
    carrot:
      line('M70 36L72 16M70 36L92 16M70 36L97 33', '47824b', 8) +
      path('M22 88Q47 12 72 36Q98 61 22 88', 'ee8a2b') +
      line('M44 47L54 55M41 67L47 71', 'c95822', 3),
    broccoli:
      path('M50 88L43 49H77L66 88Z', '89bf6a') +
      dot(42, 49, 18, '348050') +
      dot(77, 48, 18, '246b42') +
      dot(60, 34, 20, '4a9955'),
    cookie:
      dot(60, 55, 34, 'ba6c38') +
      dot(60, 51, 33, 'e7ac68') +
      [
        [45, 37],
        [66, 32],
        [82, 50],
        [58, 52],
        [39, 60],
        [69, 72],
      ]
        .map(([x, y]) => dot(x, y, 5, '6f412c'))
        .join(''),
    bread:
      rect(23, 30, 74, 55, 22, 'c57531') +
      rect(23, 26, 74, 51, 22, 'ebb159') +
      line('M47 29L40 44M64 29L57 44M81 31L74 46', 'ffdf9e', 6),
    eggs:
      path('M39 25C20 27 5 86 39 86C73 86 57 25 39 25', 'd79b64') +
      path('M73 16C52 17 32 89 73 89C113 89 94 16 73 16', 'ebc9a1') +
      line('M64 37L59 52', 'fff4cd', 6),
    fish:
      path('M17 29L43 45Q79 15 105 54Q79 92 43 63L17 79L25 54Z', '51989e') +
      dot(84, 49, 5, '123f48') +
      line('M59 43L54 54L59 65', 'a1dad1', 4),
    meat:
      path('M19 60Q21 14 67 26Q107 40 96 71Q88 89 59 78Q14 94 19 60', 'e89682') +
      path('M27 59Q31 23 63 34Q92 42 89 65Q85 80 61 70Q23 84 27 59', 'bd5347') +
      dot(70, 53, 10, 'fff1d9'),
    pasta:
      rect(36, 14, 48, 76, 4, '387b7c') +
      rect(41, 31, 38, 47, 4, 'eeb252') +
      line('M48 32V76M55 32V76M62 32V76M69 32V76', 'ffdf88'),
    ice: path('M39 47H81L60 95Z', 'd78f45') + dot(60, 39, 23, 'ed9ca2') + dot(60, 18, 6, 'c44148'),
    soap: bottle('79bfab', '2b786b') + line('M60 16V10H79', '26604c', 5) + label,
    clean: bottle('7abac9', '296d81') + rect(46, 13, 38, 10, 3, '21556c') + drop,
    paper:
      rect(30, 24, 60, 63, 12, 'd9dfde') +
      rect(30, 20, 60, 20, 10, 'ffffff') +
      rect(48, 24, 24, 11, 6, '97aba9') +
      rect(30, 35, 32, 48, 4, 'f9fcfb'),
    pet:
      bag('82b8bb', '327483') +
      dot(60, 62, 11, 'ffffff') +
      [46, 55, 65, 74].map((x, i) => dot(x, i === 0 || i === 3 ? 50 : 43, 4, 'ffffff')).join(''),
  };
  return Object.fromEntries(
    Object.entries(art).map(([key, body]) => [
      key,
      `<svg viewBox="0 0 120 108" width="100%" height="100%" focusable="false"><ellipse cx="60" cy="94" rx="34" ry="4" fill="#173b31" opacity=".09"/>${body}</svg>`,
    ])
  );
})();

// Reuse the storefront illustrations without loading individual product photos.
export function categoryIcon(key) {
  return illustrations[key] || illustrations.pantry;
}

export function photo(p) {
  const path = photos[p.product_id]?.path;
  const key = artId(p);
  const valid = /^\/images\/representative\/[\w-]+\.(jpg|jpeg|png|webp)$/i.test(path);
  const body = valid
    ? '<img loading="lazy" decoding="async" alt="" src="' + esc(path) + '">'
    : illustrations[key];
  return '<span class="photo" aria-hidden="true" data-art="' + key + '">' + body + '</span>';
}
document.addEventListener(
  'error',
  (e) => {
    if (!e.target.matches?.('.photo img')) return;
    const box = e.target.parentNode;
    if (!box) return;
    box.innerHTML = illustrations[box.dataset.art] || illustrations.basket;
  },
  true
);
