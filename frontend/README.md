# Frontend

The [SmartBasket](../README.md) storefront uses HTML, CSS and JavaScript modules. FastAPI serves the files directly, so there is no separate frontend build.

## Pages and assets

| Location | Purpose |
|---|---|
| [public/index.html](public/index.html) | Storefront, product browsing and basket |
| [public/analytics.html](public/analytics.html) | Model results and metric explanations |
| [public/css/](public/css/) | Shared styling, shopping layout and analytics styling |
| [public/images/](public/images/) | Representative photos, product mappings and photo credits |

## JavaScript modules

All modules live in [public/js/](public/js/).

| Files | Responsibility |
|---|---|
| `main.js`, `navigation.js` | Start the store and manage page navigation. |
| `api.js` | Send requests to the FastAPI backend. |
| `customer.js`, `session.js` | Switch profiles and track guest browsing activity. |
| `recommendations.js`, `products.js` | Render recommendation sections, product cards and details. |
| `basket.js`, `pricing.js` | Manage quantities, basket suggestions and simulated INR totals. |
| `images.js` | Match product IDs to photos, display fallbacks and show credits. |
| `insights.js` | Display evaluation results on the analytics page. |

Several products can share one representative photo. Check [the image mapping](public/images/smartbasket-images.json) before removing or renaming an image.
