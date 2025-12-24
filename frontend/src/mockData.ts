import type { ChatSession, CouncilModel } from "./types";

export const defaultModels: CouncilModel[] = [
  {
    id: "qwen-1_5b",
    name: "Qwen2.5 1.5B Instruct",
    ollamaModel: "qwen2.5:1.5b",
    colorClass: "bg-sky-500/10 border-sky-500/30",
    status: "idle",
    metrics: { tokens: 0 },
  },
  {
    id: "gemma2-2b",
    name: "Gemma 2 2B Instruct",
    ollamaModel: "gemma2:2b",
    colorClass: "bg-indigo-500/10 border-indigo-500/30",
    status: "idle",
    metrics: { tokens: 0 },
  },
  {
    id: "llama3_2-1b",
    name: "Llama 3.2 1B Instruct",
    ollamaModel: "llama3.2:1b",
    colorClass: "bg-emerald-500/10 border-emerald-500/30",
    status: "idle",
    metrics: { tokens: 0 },
  },
  {
    id: "smollm2-1_7b",
    name: "SmolLM2 1.7B Instruct",
    ollamaModel: "smollm2:1.7b",
    colorClass: "bg-amber-500/10 border-amber-500/30",
    status: "idle",
    metrics: { tokens: 0 },
  },
  {
    id: "tinyllama-1_1b",
    name: "TinyLlama 1.1B Instruct",
    ollamaModel: "tinyllama:1.1b",
    colorClass: "bg-rose-500/10 border-rose-500/30",
    status: "idle",
    metrics: { tokens: 0 },
  },
];

export const defaultSessions: ChatSession[] = [
  {
    id: "s-001",
    title: "Council session",
    createdAtIso: new Date().toISOString(),
  },
];
