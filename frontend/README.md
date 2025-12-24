# Pakna Council Frontend

A Vite + React shell will host the AI Council workspace where councillors inspect proposals, leave comments, and kick off decisions. The current source tree mirrors the layout of the landing/portal experience.

## Stack

- **Vite (React):** lightning-fast dev server and bundler.
- **Tailored theming:** purposeful typography and gradients keep the interface intentional rather than templated.
- **Future work:** add data fetching for the backend endpoints, integrate WebSocket updates for live sessions, and layer in view components for agendas, chat, and decision logs.

## Getting started

```bash
cd frontend
npm install
npm run dev
```

It is expected that the frontend will proxy to the FastAPI backend so councillors can query `/proposals` and manage `cycles` in real time.
