import axios from 'axios';

const DEFAULT_BASE_URL = 'http://127.0.0.1:8787';

export interface HealthResponse {
  status: string;
  timestamp: string;
}

export interface RecipeSummary {
  id: number;
  name: string;
  version: string;
}

export interface RecipeSearchResult {
  id: number;
  name: string;
  version: string;
  score: number;
}

export interface RecipeDraft {
  name: string;
  version: string;
  path: string;
  created_at: string;
  parameters: Record<string, string>;
  steps: Record<string, unknown>[];
}

export interface RecorderDraftResponse {
  path: string;
  draft: RecipeDraft;
}

export interface RunLog {
  id: number;
  status: string;
  started_at: string;
  duration_ms: number;
  mode: string;
}

export interface LocalePack {
  id: number;
  lang: string;
  synonyms_json: string;
}

export interface AnchorRead {
  id: number;
  step_id: string;
  kind: string;
  quality_score: number;
}

export type OverlayColor = [number, number, number];

export interface OverlayBoxPayload {
  label: string;
  bounds: [number, number, number, number];
  score?: number;
  color?: OverlayColor;
}

export interface OverlayRequest {
  banner?: string;
  boxes?: OverlayBoxPayload[];
  dimmed?: boolean;
  capture_modifier?: string;
}

export interface SettingsResponse {
  auto_update_enabled: boolean;
}

export interface FixStepCandidate {
  label: string;
  score: number;
  sources: string[];
  anchor: Record<string, unknown>;
  messages: string[];
}

export interface FixStepRequest {
  step_id: string;
  payload?: Record<string, unknown>;
  handle?: number;
  position?: [number, number];
  templates?: [string, unknown][];
  languages?: string[];
  prompts?: string[];
}

export interface ConditionSchema {
  name: string;
  description: string;
}

export interface PlanAction {
  step_id: string;
  type: string;
  params: Record<string, unknown>;
  preconditions: ConditionSchema[];
  postconditions: ConditionSchema[];
  timeout?: number | null;
  risk: string;
}

export interface CompilePlanResponse {
  actions: PlanAction[];
  warnings: string[];
}

export interface DescribePlanResponse {
  actions: PlanAction[];
  commentary: string[];
  confidence: number;
  assumptions: string[];
}

export interface UpdatePlanRequest {
  actions: PlanAction[];
}

export interface RefinementCorrection {
  step_id: string;
  message: string;
  applied?: boolean;
}

export interface RefinementFeedbackResponse {
  summary: Record<string, unknown>;
  notes: string[];
  actions: PlanAction[];
}

export type BackendConfig = {
  baseUrl: string;
};

export class GhostHandClient {
  private readonly baseUrl: string;

  constructor(config?: Partial<BackendConfig>) {
    this.baseUrl = config?.baseUrl ?? DEFAULT_BASE_URL;
  }

  async health(): Promise<HealthResponse> {
    const { data } = await axios.get<HealthResponse>(`${this.baseUrl}/health`);
    return data;
  }

  async listRecipes(): Promise<RecipeSummary[]> {
    const { data } = await axios.get<RecipeSummary[]>(`${this.baseUrl}/recipes`);
    return data;
  }

  async searchRecipes(query: string): Promise<RecipeSearchResult[]> {
    const { data } = await axios.get<RecipeSearchResult[]>(`${this.baseUrl}/recipes/search`, {
      params: { query }
    });
    return data;
  }

  async duplicateRecipe(recipeId: number, name: string): Promise<RecipeSummary> {
    const { data } = await axios.post<RecipeSummary>(`${this.baseUrl}/recipes/${recipeId}/duplicate`, { name });
    return data;
  }

  async exportRecipe(recipeId: number): Promise<Record<string, unknown>> {
    const { data } = await axios.get<Record<string, unknown>>(`${this.baseUrl}/recipes/${recipeId}/export`);
    return data;
  }

  async importRecipe(bundle: Record<string, unknown>): Promise<RecipeSummary> {
    const { data } = await axios.post<RecipeSummary>(`${this.baseUrl}/recipes/import`, bundle);
    return data;
  }

  async listRuns(recipeId: number): Promise<RunLog[]> {
    const { data } = await axios.get<RunLog[]>(`${this.baseUrl}/recipes/${recipeId}/runs`);
    return data;
  }

  async listAnchors(recipeId: number): Promise<AnchorRead[]> {
    const { data } = await axios.get<AnchorRead[]>(`${this.baseUrl}/recipes/${recipeId}/anchors`);
    return data;
  }

  async listLocales(): Promise<LocalePack[]> {
    const { data } = await axios.get<LocalePack[]>(`${this.baseUrl}/locales`);
    return data;
  }

  async startOverlay(request?: OverlayRequest): Promise<void> {
    await axios.post(`${this.baseUrl}/overlay/start`, request ?? {});
  }

  async stopOverlay(): Promise<void> {
    await axios.post(`${this.baseUrl}/overlay/stop`);
  }

  async listDrafts(): Promise<RecipeDraft[]> {
    const { data } = await axios.get<RecipeDraft[]>(`${this.baseUrl}/recorder/drafts`);
    return data;
  }

  async createDraft(payload: { name: string; version?: string; events: Record<string, unknown>[]; metadata?: Record<string, unknown>; parameters?: Record<string, string> }): Promise<RecorderDraftResponse> {
    const { data } = await axios.post<RecorderDraftResponse>(`${this.baseUrl}/recorder/drafts`, payload);
    return data;
  }

  async getSettings(): Promise<SettingsResponse> {
    const { data } = await axios.get<SettingsResponse>(`${this.baseUrl}/settings`);
    return data;
  }

  async updateSettings(settings: SettingsResponse): Promise<SettingsResponse> {
    const { data } = await axios.post<SettingsResponse>(`${this.baseUrl}/settings`, settings);
    return data;
  }

  async requestFixStep(payload: FixStepRequest): Promise<FixStepCandidate[]> {
    const { data } = await axios.post<{ candidates: FixStepCandidate[] }>(`${this.baseUrl}/executor/fix-step`, payload);
    return data.candidates;
  }

  async getRecipePlan(recipeId: number): Promise<CompilePlanResponse> {
    const { data } = await axios.get<CompilePlanResponse>(`${this.baseUrl}/recipes/${recipeId}/plan`);
    return data;
  }

  async updateRecipePlan(recipeId: number, payload: UpdatePlanRequest): Promise<CompilePlanResponse> {
    const { data } = await axios.post<CompilePlanResponse>(`${this.baseUrl}/recipes/${recipeId}/plan`, payload);
    return data;
  }

  async describePlan(goal: string, context?: Record<string, unknown>): Promise<DescribePlanResponse> {
    const { data } = await axios.post<DescribePlanResponse>(`${this.baseUrl}/planner/describe`, { goal, context });
    return data;
  }

  async submitRefinement(
    recipeId: number,
    payload: { status: string; steps_ok: number; steps_fail: number; corrections?: RefinementCorrection[] }
  ): Promise<RefinementFeedbackResponse> {
    const { data } = await axios.post<RefinementFeedbackResponse>(`${this.baseUrl}/planner/refine`, {
      recipe_id: recipeId,
      ...payload,
    });
    return data;
  }

  async getRefinementSummary(recipeId: number): Promise<RefinementFeedbackResponse> {
    const { data } = await axios.get<RefinementFeedbackResponse>(`${this.baseUrl}/recipes/${recipeId}/refinement`);
    return data;
  }
}

export const createGhostHandClient = (baseUrl?: string) => new GhostHandClient({ baseUrl });
