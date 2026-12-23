import type { Material, Params, Settings } from "./api";

export const TEMPLATES = {
  cabinet: "Lemari, rak, atau kabinet",
  desk: "Meja",
  tv_wall: "Dinding TV dengan WPC",
} as const;

export const ROLE_TEXT: Record<string, string> = {
  carcass: "Badan", back: "Panel belakang", front: "Pintu dan muka laci", drawer: "Kotak laci", wpc: "Bilah WPC",
};

/** Peran material yang dibutuhkan desain. Server memeriksa ulang; ini hanya menentukan pilihan yang tampil. */
export function rolesFor(p: Params): string[] {
  if (p.template === "desk") return ["carcass"];
  if (p.template === "tv_wall") return ["carcass", "back", "wpc"];
  const drawers = p.bays.some((b) => b.kind === "drawers");
  const doors = p.bays.some((b) => b.kind === "shelves" && b.doors > 0);
  return ["carcass", "back", ...(drawers || doors ? ["front"] : []), ...(drawers ? ["drawer"] : [])];
}

export function newParams(template: Params["template"], width: number, height: number, depth: number): Params {
  const base = { width, height, banding_thickness: 0 };
  if (template === "desk")
    return { template, ...base, depth, overhang: 0, rear_panel_height: 300, front_rail_height: 100, top_load_kg_per_m: null };
  if (template === "tv_wall")
    return {
      template, ...base, wpc_width: Math.round(width * 0.6), console_height: 350, console_depth: depth, console_z: 200,
      console_bays: Math.max(1, Math.round(width / 600)), console_load_kg_per_m: null, max_backing_width: 1200,
    };
  return {
    template, ...base, depth, construction: "top_between_sides", plinth_height: 0, plinth_setback: 40,
    adjustable_shelves: false, shelf_setback: 20, shelf_load_kg_per_m: null, front_gap: 3, door_standoff: 2,
    slide_clearance: 13, wall_anchor: false, bays: [{ kind: "shelves", shelves: 2, doors: 0 }],
  };
}

export const newSettings = (): Settings => ({
  kerf: 3, trim: 10, strategy: "auto", labor: 0, transport: 0, cutting_service: 0, installation: 0, contingency_percent: 0,
});

const USUAL: Record<string, Record<string, number>> = {
  cabinet: { carcass: 18, back: 6, front: 15, drawer: 12 }, desk: { carcass: 18 }, tv_wall: { carcass: 18, back: 9 },
};

/** Pilihan awal material: multipleks dengan tebal lazim. Peran yang tidak cocok dibiarkan kosong. */
export function suggestMaterials(p: Params, chosen: Record<string, string>, all: Material[]): Record<string, string> {
  const out: Record<string, string> = {};
  for (const role of rolesFor(p)) {
    const kept = all.find((m) => m.id === chosen[role]);
    const match = kept ?? (role === "wpc"
      ? all.find((m) => m.form === "strip")
      : all.find((m) => m.category === "Multipleks" && m.nominal_thickness === USUAL[p.template]?.[role]));
    if (match) out[role] = match.id;
  }
  return out;
}

export const mm = (v: number) => (Math.round(v * 10) / 10).toString().replace(".", ",");
export const rupiah = (v: number) => `Rp ${Math.round(v).toLocaleString("id-ID")}`;
/** Tanggal hari ini menurut jam laptop, bukan UTC. */
export const today = () => {
  const d = new Date();
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
};
export const day = (iso: string) => new Date(iso).toLocaleDateString("id-ID", { day: "numeric", month: "short", year: "numeric" });
