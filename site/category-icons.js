// One icon per product category, shared by the Product filter and any table that lists categories.
// Icons are 24x24 line drawings that take the text colour. To add a category: add its name to
// BY_CATEGORY below and point it at one of the shapes in SHAPES (or add a new shape).
// A category with no entry shows the paw, so a new category in the data never breaks the page.
(function () {
  "use strict";

  const SHAPES = {
    paw: '<circle cx="6" cy="11" r="2"/><circle cx="10" cy="6.5" r="2"/><circle cx="14" cy="6.5" r="2"/><circle cx="18" cy="11" r="2"/><path d="M12 12.5c-3.5 0-5.5 3-5.5 5s2 2.5 5.5 1.3c3.5 1.2 5.5.7 5.5-1.3s-2-5-5.5-5z"/>',
    bone: '<path d="M8 8l8 8"/><circle cx="6.5" cy="8.5" r="2"/><circle cx="8.5" cy="6.5" r="2"/><circle cx="15.5" cy="17.5" r="2"/><circle cx="17.5" cy="15.5" r="2"/>',
    fish: '<path d="M3 12c3-5 9-6 13-2l5-3v10l-5-3c-4 4-10 3-13-2z"/><circle cx="8" cy="11" r=".8"/>',
    bowl: '<path d="M3 12h18a9 9 0 0 1-18 0z"/><path d="M8 8l1-3M12 8V4M16 8l-1-3"/>',
    can: '<path d="M5 6c0-1.7 3-3 7-3s7 1.3 7 3-3 3-7 3-7-1.3-7-3z"/><path d="M5 6v12c0 1.7 3 3 7 3s7-1.3 7-3V6"/><path d="M5 12c0 1.7 3 3 7 3s7-1.3 7-3"/>',
    leaf: '<path d="M5 19c0-9 5-14 14-14 0 9-5 14-14 14z"/><path d="M5 19l8-8"/>',
    cup: '<path d="M4 10h14v4a6 6 0 0 1-6 6h-2a6 6 0 0 1-6-6z"/><path d="M18 11h2a2 2 0 0 1 0 4h-2M8 3c0 2 2 2 2 4M13 3c0 2 2 2 2 4"/>',
    bottle: '<path d="M10 3h4v3h-4z"/><path d="M8 6h8v15H8z"/><path d="M8 12h8"/><path d="M12 14.5v2"/>',
    ball: '<circle cx="12" cy="12" r="9"/><path d="M4 8.5c5 1.5 11 1.5 16 0M4 15.5c5-1.5 11-1.5 16 0"/>',
    litter: '<path d="M3 11h18l-2 9H5z"/><path d="M6 11V8h12v3"/><path d="M9 15h.01M13 16h.01M16 14.5h.01"/>',
    post: '<path d="M5 21h14M12 21V7"/><path d="M8 7h8"/><path d="M9.5 11l5 2M9.5 15l5 2"/><circle cx="12" cy="4.5" r="1.8"/>',
    collar: '<ellipse cx="12" cy="9" rx="8" ry="4.5"/><path d="M12 13.5v2"/><circle cx="12" cy="18" r="2.2"/>',
    leash: '<circle cx="6.5" cy="17.5" r="3.2"/><path d="M9 15.5c3-2 3-6 7-8"/><path d="M16 7.5l3 3-2.5 1.5"/>',
    harness: '<path d="M8 4v8a4 4 0 0 0 8 0V4"/><path d="M12 16v5M5 8h14"/>',
    shirt: '<path d="M8 4L3 8l3 3 2-1v10h8V10l2 1 3-3-5-4a4 4 0 0 1-8 0z"/>',
    umbrella: '<path d="M3 12a9 9 0 0 1 18 0z"/><path d="M12 12v6a2 2 0 0 0 4 0"/>',
    bed: '<path d="M3 20v-8a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v8M3 16h18"/><path d="M6 10V7h12v3"/>',
    comb: '<rect x="4" y="3" width="16" height="6" rx="1.5"/><path d="M6.5 9v8M10 9v8M14 9v8M17.5 9v8"/>',
    cross: '<path d="M9 3h6v6h6v6h-6v6H9v-6H3V9h6z"/>',
    pill: '<g transform="rotate(-40 12 12)"><rect x="2.5" y="8" width="19" height="8" rx="4"/><path d="M12 8v8"/></g>',
    spray: '<path d="M7 10h7v11H7z"/><path d="M8.5 10V6h5l2 2"/><path d="M18 5h2.5M18 8h2.5M18 11h2.5"/>',
    gift: '<rect x="3" y="9" width="18" height="12"/><path d="M12 9v12M3 14h18"/><path d="M12 9C8 9 6 7.5 7.5 5.5S11.5 6 12 9c.5-3 3-4.5 4.5-3.5S16 9 12 9z"/>',
    flower: '<circle cx="12" cy="12" r="2.3"/><circle cx="12" cy="5.8" r="2.3"/><circle cx="12" cy="18.2" r="2.3"/><circle cx="5.8" cy="12" r="2.3"/><circle cx="18.2" cy="12" r="2.3"/>',
    tag: '<path d="M3 12V4h8l10 10-8 8z"/><circle cx="7.5" cy="8.5" r="1.3"/>',
  };

  // Category name (as it appears in the offtake files) -> shape.
  const BY_CATEGORY = {
    "Dog Treats": "bone",
    "Cat Treats": "fish",
    "Dry Dog Food": "bowl",
    "Dry Cat Food": "bowl",
    "Wet Dog Food": "can",
    "Wet Cat Food": "can",
    "Fresh Dog Food": "leaf",
    "Dog Broth": "cup",
    "Dog Shampoos": "bottle",
    "Cat Shampoos": "bottle",
    "Dog Toys": "ball",
    "Cat Toys": "ball",
    "Cat Litter": "litter",
    "Cat Scratcher": "post",
    "Collars": "collar",
    "Leashes": "leash",
    "Harness": "harness",
    "Pet Apparel": "shirt",
    "Dog Raincoat": "umbrella",
    "Pet Beds": "bed",
    "Pet Grooming": "comb",
    "Pet Health & Hygiene": "cross",
    "Pet Supplements": "pill",
    "Pet Tick & Flea Spray": "spray",
    "Gift Packs": "gift",
    "Pet Rakhi": "flower",
    "Pet Accessories": "tag",
  };

  function shapeFor(category) {
    return BY_CATEGORY[category] || "paw";
  }

  // Inline SVG for a category. Pass a CSS class to size it.
  function categoryIcon(category, cls) {
    return '<svg class="' + (cls || "cat-icon") + '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" ' +
      'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + SHAPES[shapeFor(category)] + "</svg>";
  }

  window.HUFT_ICONS = { SHAPES, BY_CATEGORY, shapeFor, categoryIcon };
})();
