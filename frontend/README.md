# Pakna Council Frontend

Vite + React + TypeScript UI for Pakna Council.

## Dev

Runs at `http://127.0.0.1:5173/` and proxies `/api/*` to the Django backend on `http://127.0.0.1:8000/`.

```bash
npm install
npm run dev
```

## Production build (served by Django)

Django serves the built SPA from `frontend/dist`.

```bash
npm run build
```
