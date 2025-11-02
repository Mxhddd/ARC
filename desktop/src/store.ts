import { create } from 'zustand';
import {
  GhostHandClient,
  createGhostHandClient,
  RecipeSummary,
  LocalePack,
  RecipeDraft,
  RecipeSearchResult,
  SettingsResponse,
  FixStepCandidate,
  FixStepRequest,
  PlanAction,
  DescribePlanResponse,
  RefinementFeedbackResponse
} from './api';

type Status = 'idle' | 'loading' | 'ready' | 'error';

interface AppState {
  client: GhostHandClient;
  baseUrl: string;
  status: Status;
  healthMessage?: string;
  recipes: RecipeSummary[];
  locales: LocalePack[];
  selectedRecipe?: RecipeSummary;
  overlayActive: boolean;
  error?: string;
  searchResults: RecipeSearchResult[];
  drafts: RecipeDraft[];
  settings?: SettingsResponse;
  plan: PlanAction[];
  planWarnings: string[];
  planLoading: boolean;
  refinement?: RefinementFeedbackResponse;
  fixStep: {
    open: boolean;
    loading: boolean;
    candidates: FixStepCandidate[];
    error?: string;
    lastRequest?: FixStepRequest;
  };
  setBaseUrl(url: string): void;
  refresh(): Promise<void>;
  selectRecipe(id: number): void;
  setOverlayActive(active: boolean): void;
  search(query: string): Promise<void>;
  loadDrafts(): Promise<void>;
  refreshSettings(): Promise<void>;
  toggleAutoUpdate(enabled: boolean): Promise<void>;
  loadPlan(recipeId: number): Promise<void>;
  savePlan(recipeId: number, actions: PlanAction[]): Promise<void>;
  describeGoal(goal: string, context?: Record<string, unknown>): Promise<DescribePlanResponse>;
  loadRefinement(recipeId: number): Promise<void>;
  requestFixStep(request: FixStepRequest): Promise<void>;
  closeFixStep(): void;
}

export const useAppStore = create<AppState>((set, get) => ({
  client: createGhostHandClient(),
  baseUrl: 'http://127.0.0.1:8787',
  status: 'idle',
  recipes: [],
  locales: [],
  overlayActive: false,
  searchResults: [],
  drafts: [],
  plan: [],
  planWarnings: [],
  planLoading: false,
  fixStep: { open: false, loading: false, candidates: [] },
  async refresh() {
    set({ status: 'loading', error: undefined });
    try {
      const { client } = get();
      const [health, recipes, locales, drafts, settings] = await Promise.all([
        client.health(),
        client.listRecipes(),
        client.listLocales(),
        client.listDrafts(),
        client.getSettings()
      ]);
      set({
        status: 'ready',
        healthMessage: `${health.status} @ ${new Date(health.timestamp).toLocaleString()}`,
        recipes,
        locales,
        drafts,
        settings
      });
    } catch (error) {
      set({ status: 'error', error: (error as Error).message });
    }
  },
  setBaseUrl(baseUrl: string) {
    set({ baseUrl, client: createGhostHandClient(baseUrl) });
  },
  selectRecipe(id: number) {
    const { recipes } = get();
    set({ selectedRecipe: recipes.find((item) => item.id === id) });
  },
  setOverlayActive(active: boolean) {
    set({ overlayActive: active });
  },
  async search(query: string) {
    if (!query.trim()) {
      set({ searchResults: [] });
      return;
    }
    const { client } = get();
    const results = await client.searchRecipes(query);
    set({ searchResults: results });
  },
  async loadDrafts() {
    const { client } = get();
    const drafts = await client.listDrafts();
    set({ drafts });
  },
  async refreshSettings() {
    const { client } = get();
    const settings = await client.getSettings();
    set({ settings });
  },
  async toggleAutoUpdate(enabled: boolean) {
    const { client } = get();
    const settings = await client.updateSettings({ auto_update_enabled: enabled });
    set({ settings });
  },
  async loadPlan(recipeId: number) {
    const { client } = get();
    set({ planLoading: true });
    try {
      const response = await client.getRecipePlan(recipeId);
      set({ plan: response.actions, planWarnings: response.warnings, planLoading: false });
    } catch (error) {
      set({ planLoading: false, error: (error as Error).message });
    }
  },
  async savePlan(recipeId: number, actions: PlanAction[]) {
    const { client } = get();
    set({ planLoading: true });
    try {
      const response = await client.updateRecipePlan(recipeId, { actions });
      set({ plan: response.actions, planWarnings: response.warnings, planLoading: false });
    } catch (error) {
      set({ planLoading: false, error: (error as Error).message });
    }
  },
  async describeGoal(goal: string, context?: Record<string, unknown>) {
    const { client } = get();
    return client.describePlan(goal, context);
  },
  async loadRefinement(recipeId: number) {
    const { client } = get();
    const response = await client.getRefinementSummary(recipeId);
    set({ refinement: response });
  },
  async requestFixStep(request: FixStepRequest) {
    const { client, fixStep } = get();
    set({ fixStep: { ...fixStep, open: true, loading: true, error: undefined, lastRequest: request } });
    try {
      const candidates = await client.requestFixStep(request);
      set({ fixStep: { open: true, loading: false, candidates, lastRequest: request } });
    } catch (error) {
      set({ fixStep: { open: true, loading: false, candidates: [], lastRequest: request, error: (error as Error).message } });
    }
  },
  closeFixStep() {
    const { fixStep } = get();
    set({ fixStep: { ...fixStep, open: false } });
  }
}));
