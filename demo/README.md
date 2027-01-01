# SmartBasket demo

The demo uses four fictional shopping histories. It keeps the original product catalogue and aggregate product relationships. The full build and demo use separate serving directories.

## Run with Docker

Start Docker Desktop. From the repository root, use the following commands in Windows CMD. The build requires the four local Parquet files listed below, the frontend assets and the aggregate evaluation CSVs.

```cmd
docker build -f Dockerfile.demo -t smartbasket:1.1-demo .
docker run -d --name smartbasket-demo -p 127.0.0.1:8001:8000 smartbasket:1.1-demo
python demo\check.py
```

If the container already exists, use `docker start smartbasket-demo` instead of creating it again. Open [the store](http://127.0.0.1:8001) once it starts.

## What runs where

- The build reads products, popular_products, associations and similar_products from `data/serving/`. It generates shopper histories and recommendation tables in `data/demo/`.
- The demo ranks repeat purchases by frequency and recency. Related products and popularity drive discovery. Basket suggestions respond to the selected products.
- The analytics dashboard reports the full offline experiment across 206,209 customers. The demo does not retrain the model.
- Azure Container Apps pulls the image from a private registry using a managed identity with AcrPull. The app listens on port 8000 and can scale from zero to one replica.

## Verification

Run `python demo/check.py` against localhost or supply the HTTPS origin as the first argument. The script checks both pages, the demo flag, shopper count, guest results, orders, recommendations, basket responses, metrics and invalid shopper requests. It sends test requests and makes no deployment changes.

Keep the full image private. Before sharing the hosted demo, review access rules and permissions for the catalogue, aggregate data and photographs. Fictional shopper histories address only the customer data.
