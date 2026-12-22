"use client";
import type { Bay, CabinetParams, Material, Params, Settings } from "@/lib/api";
import { mm, ROLE_TEXT, rolesFor } from "@/lib/design";
import { Button, Num, Pick, Tick } from "./ui";

export interface Draft { params: Params; materials: Record<string, string>; settings: Settings }

const Group = ({ title, children, open = true }: { title: string; children: React.ReactNode; open?: boolean }) => (
  <details open={open} className="border-b border-line pb-4">
    <summary className="cursor-pointer py-3 font-semibold">{title}</summary>
    <div className="space-y-3">{children}</div>
  </details>
);
const Two = ({ children }: { children: React.ReactNode }) => <div className="grid grid-cols-2 gap-3">{children}</div>;

export default function ParamsForm({ draft, materials, onChange }: { draft: Draft; materials: Material[]; onChange: (d: Draft) => void }) {
  const p = draft.params, s = draft.settings;
  const set = (patch: object) => onChange({ ...draft, params: { ...p, ...patch } as Params });
  const cfg = (patch: Partial<Settings>) => onChange({ ...draft, settings: { ...s, ...patch } });
  const len = (label: string, key: string, hint?: string) =>
    <Num label={label} unit="mm" hint={hint} value={(p as unknown as Record<string, number>)[key]!} onChange={(v) => v !== null && set({ [key]: v })} />;
  const load = (label: string, key: string) =>
    <Num label={label} unit="kg/m" optional value={(p as unknown as Record<string, number | null>)[key] ?? null} onChange={(v) => set({ [key]: v || null })}
      hint="Buku penuh sekitar 50 kg per meter. Kosong berarti lendutan tidak diperiksa." />;
  const options = (role: string) => materials.filter((m) => (m.form === "strip") === (role === "wpc"))
    .map((m) => [m.id, `${m.name}${m.measured_thickness ? `, terukur ${mm(m.measured_thickness)}` : ""}`] as const);

  return (
    <div>
      <Group title="Ukuran luar">
        <Two>{len("Lebar", "width")}{len("Tinggi", "height")}{p.template !== "tv_wall" && len("Kedalaman", "depth")}</Two>
      </Group>
      {p.template === "cabinet" && <Cabinet p={p} set={set} len={len} load={load} />}
      {p.template === "desk" && (
        <Group title="Rangka">
          <Two>
            {len("Balok depan", "front_rail_height", "Tinggi balok. 0 = tanpa balok")}
            {len("Pengaku belakang", "rear_panel_height")}
            {len("Daun menjorok", "overhang", "Per sisi kiri dan kanan")}
          </Two>
          {load("Beban rencana daun meja", "top_load_kg_per_m")}
        </Group>
      )}
      {p.template === "tv_wall" && (
        <Group title="WPC dan konsol">
          <Two>
            {len("Lebar bidang WPC", "wpc_width")}
            {len("Tinggi konsol dari lantai", "console_z")}
            {len("Tinggi konsol", "console_height")}
            {len("Kedalaman konsol", "console_depth")}
            <Num label="Kompartemen" integer min={1} value={p.console_bays} onChange={(v) => v && set({ console_bays: v })} />
            {len("Lebar panel dasar", "max_backing_width", "Maksimal per lembar")}
          </Two>
          {load("Beban rencana konsol", "console_load_kg_per_m")}
        </Group>
      )}
      <Group title="Material">
        {rolesFor(p).map((r) => (
          <Pick key={r} label={ROLE_TEXT[r]!} value={draft.materials[r] ?? ""} options={options(r)}
            onChange={(v) => onChange({ ...draft, materials: { ...draft.materials, [r]: v } })} />
        ))}
        {len("Tebal edge banding", "banding_thickness", "0 = tanpa edge banding")}
      </Group>
      <Group title="Pemotongan" open={false}>
        <Two>
          <Num label="Kerf" unit="mm" value={s.kerf} onChange={(v) => v !== null && cfg({ kerf: v })} hint="Tebal mata gergaji" />
          <Num label="Trim tepi" unit="mm" value={s.trim} onChange={(v) => v !== null && cfg({ trim: v })} hint="Tepi lembar yang dibuang" />
        </Two>
      </Group>
      <Group title="Biaya lain" open={false}>
        <Two>
          {([["labor", "Upah"], ["transport", "Transportasi"], ["cutting_service", "Jasa potong"], ["installation", "Pemasangan"]] as const).map(([k, t]) =>
            <Num key={k} label={t} unit="Rp" integer value={s[k]} onChange={(v) => v !== null && cfg({ [k]: v })} />)}
          <Num label="Cadangan" unit="%" value={Number(s.contingency_percent)} onChange={(v) => v !== null && cfg({ contingency_percent: v })} />
        </Two>
      </Group>
    </div>
  );
}

function Cabinet({ p, set, len, load }: {
  p: CabinetParams; set: (x: Partial<CabinetParams>) => void;
  len: (l: string, k: string, h?: string) => React.ReactNode; load: (l: string, k: string) => React.ReactNode;
}) {
  const bay = (i: number, b: Bay) => set({ bays: p.bays.map((x, j) => (j === i ? b : x)) });
  const fronts = p.bays.some((b) => b.kind === "drawers" || b.doors > 0);
  return (
    <>
      <Group title="Kompartemen">
        {p.bays.map((b, i) => (
          <fieldset key={i} className="rounded border border-line p-3">
            <legend className="px-1 text-mute">Kompartemen {i + 1}</legend>
            <Two>
              <Pick label="Isi" value={b.kind} options={[["shelves", "Rak"], ["drawers", "Laci"]]}
                onChange={(k) => bay(i, k === "shelves" ? { kind: k, shelves: 2, doors: 0, width: b.width } : { kind: k, drawers: 3, width: b.width })} />
              {b.kind === "shelves"
                ? <Num label="Jumlah rak" integer value={b.shelves} onChange={(v) => v !== null && bay(i, { ...b, shelves: v })} />
                : <Num label="Jumlah laci" integer min={1} value={b.drawers} onChange={(v) => v && bay(i, { ...b, drawers: v })} />}
              {b.kind === "shelves" && (
                <Pick label="Pintu" value={String(b.doors)} options={[["0", "Tanpa pintu"], ["1", "1 daun"], ["2", "2 daun"]]}
                  onChange={(v) => bay(i, { ...b, doors: Number(v) })} />
              )}
              <Num label="Lebar bersih" unit="mm" optional value={b.width ?? null} onChange={(v) => bay(i, { ...b, width: v || null })} hint="Kosong = dibagi rata" />
            </Two>
            {p.bays.length > 1 && <Button kind="quiet" className="mt-1 -ml-3" onClick={() => set({ bays: p.bays.filter((_, j) => j !== i) })}>Hapus kompartemen</Button>}
          </fieldset>
        ))}
        <Button disabled={p.bays.length >= 8} onClick={() => set({ bays: [...p.bays, { ...p.bays.at(-1)!, width: null }] })}>Tambah kompartemen</Button>
        {load("Beban rencana rak", "shelf_load_kg_per_m")}
        <Tick label="Rak bisa dipindah (pakai pin)" checked={p.adjustable_shelves} onChange={(v) => set({ adjustable_shelves: v })} />
      </Group>
      <Group title="Konstruksi">
        <Tick label="Ikat ke dinding" checked={p.wall_anchor} onChange={(v) => set({ wall_anchor: v })} />
        <Pick label="Panel atas" value={p.construction} onChange={(v) => set({ construction: v })}
          options={[["top_between_sides", "Di antara panel samping"], ["top_over_sides", "Menutup panel samping"]]} />
        <Two>
          {len("Tinggi plint", "plinth_height", "0 = tanpa plint")}
          {p.plinth_height > 0 && len("Plint mundur", "plinth_setback")}
          {fronts && len("Celah pintu dan laci", "front_gap")}
          {fronts && len("Rak mundur dari pintu", "shelf_setback")}
          {p.bays.some((b) => b.kind === "drawers") && len("Ruang rel per sisi", "slide_clearance", "Ikuti rel yang dibeli")}
        </Two>
      </Group>
    </>
  );
}
