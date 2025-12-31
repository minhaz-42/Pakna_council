export type CouncilMode = "council";

export type CouncilType = "general" | "math";

export type ModelStatus = "idle" | "processing" | "completed" | "error";

export type Verdict = "unmarked" | "correct" | "wrong";

export type ChatRole = "user" | "model";

export type ModelMetrics = {
  startedAtMs?: number;
  firstTokenAtMs?: number;
  completedAtMs?: number;
  tokens: number;
};

export type CouncilModel = {
  id: string;
  name: string;
  ollamaModel?: string;
  colorClass: string;
  status: ModelStatus;
  metrics: ModelMetrics;
};

export type ChatMessage = {
  id: string;
  dbId?: string;
  sessionId: string;
  councilType?: CouncilType;
  role: ChatRole;
  modelId?: string;
  // Council final metadata (best model selected / elected)
  bestModelId?: string;
  bestModelTag?: string;
  bestModelName?: string;
  // Math council may expose the synthesis model tag separately.
  synthModelTag?: string;
  createdAtIso: string;
  text: string;
  verdict?: Verdict;
  contentType?: "text" | "image" | "video";
  imageDataUrl?: string;
  resultUrl?: string;
};

export type ChatSession = {
  id: string;
  dbId?: string;
  title: string;
  createdAtIso: string;
  starred?: boolean;
};
