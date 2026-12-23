export type Status = "PASS" | "WARNING" | "FAIL" | "NOT_VERIFIED";
export type VersionStatus = "CONCEPT" | "VALIDATED" | "PRODUCTION_READY";

export interface Material {
  id: string; name: string; category: string; form: "sheet" | "strip"; nominal_thickness: number;
  measured_thickness: number | null; stock_length: number; stock_width: number; cover_width: number | null;
  has_grain: boolean; e_modulus: number | null; density: number | null; properties_verified: boolean;
}
export type MaterialInput = Omit<Material, "id">;
export interface Price {
  id: string; item_key: string; amount: number; pack_size: number; source: string; day: string;
  basis: "verified" | "estimated";
}
export type PriceInput = Omit<Price, "id">;

export interface ShelfBay { kind: "shelves"; shelves: number; doors: number; width?: number | null }
export interface DrawerBay { kind: "drawers"; drawers: number; width?: number | null }
export type Bay = ShelfBay | DrawerBay;
interface Common { width: number; height: number; banding_thickness: number }
export interface CabinetParams extends Common {
  template: "cabinet"; depth: number; bays: Bay[]; construction: "top_between_sides" | "top_over_sides";
  plinth_height: number; plinth_setback: number; adjustable_shelves: boolean; shelf_setback: number;
  shelf_load_kg_per_m: number | null; front_gap: number; door_standoff: number; slide_clearance: number;
  wall_anchor: boolean;
}
export interface DeskParams extends Common {
  template: "desk"; depth: number; overhang: number; rear_panel_height: number; front_rail_height: number;
  top_load_kg_per_m: number | null;
}
export interface TvWallParams extends Common {
  template: "tv_wall"; wpc_width: number; console_height: number; console_depth: number; console_z: number;
  console_bays: number; console_load_kg_per_m: number | null; max_backing_width: number;
}
export type Params = CabinetParams | DeskParams | TvWallParams;

export interface Settings {
  kerf: number; trim: number; strategy: string; labor: number; transport: number; cutting_service: number;
  installation: number; contingency_percent: number | string;
}
export interface Box { x: number; y: number; z: number; dx: number; dy: number; dz: number }
export interface Part {
  code: string; name: string; group: string; quantity: number; length: number; width: number; thickness: number;
  cut_length: number; cut_width: number; grain_locked: boolean; boxes: Box[];
  banding: { l1: boolean; l2: boolean; w1: boolean; w2: boolean };
  material?: string; material_key?: string;
}
export interface Check { name: string; status: Status; message: string; basis: "calculated" | "estimated" }
export interface Preview { width: number; height: number; depth: number; checks: Check[]; components: Part[] }
export interface BomItem {
  id: string; item_key: string; category: string; name: string; quantity: string; unit: string; basis: string;
  sources: string[]; buy_quantity: number; total: number | null; price: Omit<Price, "id" | "item_key"> | null;
}
export interface Placement { code: string; x: number; y: number; length: number; width: number; rotated: boolean }
export interface Cut { axis: "x" | "y"; position: number; start: number; end: number }
export interface CuttingJob {
  id: string; material_key: string; form: "sheet" | "strip"; kerf: number; trim: number;
  quality: "FEASIBLE" | "BEST_FOUND" | "OPTIMAL"; utilization: number | null; scrap_percent: number | null;
  patterns: (Sheet & { id: string })[];
}
export interface VersionSummary {
  id: string; number: number; status: VersionStatus; note: string; created_at: string; approved_at: string | null;
  params: Params; materials: Record<string, Material & { key: string }>; settings: Settings;
  cost: { goods: number; contingency: number; total: number; missing: string[] };
}
export interface Version extends VersionSummary {
  components: Part[]; checks: Check[]; bom: BomItem[]; cutting: CuttingJob[];
  documents: { kind: "pdf" | "xlsx"; filename: string }[];
}
export interface Project {
  id: string; name: string; budget: number | null; versions: VersionSummary[]; tasks_total: number; tasks_done: number;
}

export interface Sheet { sheet_no: number; cuts: Cut[]; offcuts: number[][]; placements: Placement[] }
export interface ShoppingLine {
  item_key: string; category: string; name: string; unit: string; need: string; bought: string; missing: string;
  extra: string; price: BomItem["price"];
}
export interface Purchase {
  id: string; item_key: string; name: string; unit: string; packs: number; pack_size: number; pack_price: number;
  source: string; day: string;
}
export type ExpenseKind = "labor" | "transport" | "cutting_service" | "installation" | "other";
export interface Expense { id: string; category: ExpenseKind; amount: number; note: string; day: string }
export interface TaskInput { name: string; done: boolean; estimated_hours: number | null; actual_hours: number | null; note: string }
export interface Task extends Omit<TaskInput, "done"> { id: string; done_at: string | null }
export interface Execution {
  shopping: ShoppingLine[]; purchases: Purchase[]; expenses: Expense[]; tasks: Task[]; cut_blocked: string | null;
  cost: { rows: { name: string; estimate: number; complete: boolean; actual: number }[]; estimate: number; actual: number; complete: boolean };
  plan: { material_key: string; name: string; form: "sheet" | "strip"; sheets: (Sheet & { cut_id: string | null; cut_at: string | null })[] }[];
  reused: { code: string; name: string; quantity: number; length: number; width: number }[];
  unused: { material: string; name: string; length: number; width: number }[];
}
type Change<T> = Record<string, { before: T | null; after: T | null }>;
export interface Comparison {
  params: Change<unknown>; assembly_affected: boolean;
  components: Change<{ code: string; quantity: number; cut_length: number; cut_width: number; thickness: number }>;
  bom: Change<{ name: string; quantity: string; unit: string }>;
}

async function call<T>(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  let r: Response;
  try {
    r = await fetch(`/api${path}`, {
      method, signal, headers: body === undefined ? undefined : { "content-type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (e) {
    if (signal?.aborted) throw e;
    throw new Error("Aplikasi tidak menjawab. Pastikan jendela Woodcraft Studio masih berjalan.");
  }
  if (r.status === 204) return undefined as T;
  const data = await r.json().catch(() => null);
  if (!r.ok) throw new Error(message(data?.detail) ?? `Permintaan gagal (${r.status})`);
  return data as T;
}

function message(detail: unknown): string | undefined {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail))
    return detail.map((d) => `${(d.loc ?? []).filter((x: unknown) => x !== "body").join(" › ")}: ${d.msg}`).join("; ");
}

export const api = {
  materials: () => call<Material[]>("GET", "/materials"),
  addStarter: () => call<{ added: number }>("POST", "/materials/starter"),
  saveMaterial: (m: MaterialInput, id?: string) =>
    id ? call<Material>("PUT", `/materials/${id}`, m) : call<Material>("POST", "/materials", m),
  archiveMaterial: (id: string) => call<void>("DELETE", `/materials/${id}`),
  prices: () => call<Price[]>("GET", "/prices"),
  addPrice: (p: PriceInput) => call<Price>("POST", "/prices", p),
  projects: () => call<Project[]>("GET", "/projects"),
  addProject: (p: { name: string; budget: number | null }) => call<Project>("POST", "/projects", p),
  editProject: (id: string, p: { name: string; budget: number | null }) => call<Project>("PUT", `/projects/${id}`, p),
  archiveProject: (id: string) => call<void>("DELETE", `/projects/${id}`),
  preview: (b: { params: Params; materials: Record<string, string>; trim: number }, s: AbortSignal) =>
    call<Preview>("POST", "/preview", b, s),
  version: (id: string) => call<Version>("GET", `/versions/${id}`),
  addVersion: (project: string, b: { params: Params; materials: Record<string, string>; settings: Settings; note: string }) =>
    call<Version>("POST", `/projects/${project}/versions`, b),
  approve: (id: string, acknowledged: string[]) => call<Version>("POST", `/versions/${id}/approve`, { acknowledged }),
  reprice: (id: string) => call<Version>("POST", `/versions/${id}/reprice`),
  execution: (version: string) => call<Execution>("GET", `/versions/${version}/execution`),
  buy: (version: string, b: { item_key: string; packs: number; pack_size: number; pack_price: number; source: string; day: string; save_price: boolean }) =>
    call<Purchase>("POST", `/versions/${version}/purchases`, b),
  deletePurchase: (id: string) => call<void>("DELETE", `/purchases/${id}`),
  addExpense: (project: string, b: Omit<Expense, "id">) => call<Expense>("POST", `/projects/${project}/expenses`, b),
  deleteExpense: (id: string) => call<void>("DELETE", `/expenses/${id}`),
  addTask: (project: string, t: TaskInput) => call<Task>("POST", `/projects/${project}/tasks`, t),
  saveTask: (id: string, t: TaskInput) => call<Task>("PUT", `/tasks/${id}`, t),
  deleteTask: (id: string) => call<void>("DELETE", `/tasks/${id}`),
  orderTasks: (project: string, ids: string[]) => call<void>("PUT", `/projects/${project}/tasks/order`, { ids }),
  markCut: (version: string, b: { material_key: string; sheet_no: number }) => call<void>("POST", `/versions/${version}/cuts`, b),
  undoCut: (id: string) => call<void>("DELETE", `/cuts/${id}`),
  compare: (a: string, b: string) => call<Comparison>("GET", `/versions/${a}/compare/${b}`),
};
