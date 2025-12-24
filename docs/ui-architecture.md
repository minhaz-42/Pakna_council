# AI Council UI (scaffold)

## Component architecture (text diagram)

App
- Sidebar
  - Sessions list (+ Chat)
  - Models on Port (selector)
  - RAG controls (toggle, directory input, indexed files)
- ChatPanel
  - Header (system status)
  - User message bubble (right aligned)
  - ModelResponseCard[] (multi-model responses)
    - StatusDot
    - Metrics row (elapsed, TTFT, tokens, tokens/sec)
    - Response text area
    - Correct/Wrong toggles
- BottomBar
  - System monitoring strip (module/check line)
  - Voice/Web placeholders
  - Mode buttons (Research | Council | Custom)
  - Regenerate / Export / Clear placeholders
  - Message input + Send

## State flow (Zustand)

- User submits input in BottomBar -> `sendUserMessage(text)`
- Store appends a user message
- Store chooses target models:
  - `mode === "council"` => all models
  - otherwise => only `selectedModelId`
- For each target model:
  - create an empty model message
  - mark model status `processing`
  - set `startedAtMs`
  - simulate streaming by appending text chunks over time
  - mark `firstTokenAtMs` on first chunk
  - increment token counts while streaming
  - on completion: set `completedAtMs` and status `completed`
- User can mark any model message as `correct`/`wrong` (wrong shows overlay)
- Regenerate repeats the last user prompt

## Folder structure (frontend)

- src/
  - components/
    - BottomBar.tsx
    - ChatPanel.tsx
    - ModelResponseCard.tsx
    - Sidebar.tsx
    - StatusDot.tsx
  - store/
    - councilStore.ts
  - mockData.ts
  - types.ts
  - App.tsx
  - main.tsx
  - styles.css

## Mock models

Defined in `src/mockData.ts` and includes example council members like:
- Qwen2.5-3B-Instruct-AWQ
- Llama-3.1-8B-Instruct
- Mistral-7B-Instruct
- Phi-4-Mini-Instruct
