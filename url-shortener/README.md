# URL Shortener

A lightweight, zero-dependency URL shortener built with Python's standard library (`http.server` + `sqlite3`).

## Run locally

```bash
python app.py
```

Then open http://127.0.0.1:8000 in your browser, or use the JSON API:

```bash
curl -X POST http://127.0.0.1:8000/shorten \
  -H "Content-Type: application/json" \
  -d '{"url": "https://example.com"}'
```

## Run tests

```bash
python -m unittest -v
```
