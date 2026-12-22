"use client";
import { useEffect, useState } from "react";
import { api, type Material, type MaterialInput, type Price } from "@/lib/api";
import { day, mm, rupiah } from "@/lib/design";
import { PriceDialog } from "./PriceDialog";
import { Button, Dialog, Field, input, Notice, Num, Pick, Table, Tick, useAction } from "./ui";

const BLANK: MaterialInput = {
  name: "", category: "Multipleks", form: "sheet", nominal_thickness: 18, measured_thickness: null, stock_length: 2440,
  stock_width: 1220, cover_width: null, has_grain: true, e_modulus: null, density: null, properties_verified: false,
};
const CATEGORIES = ["Multipleks", "Blockboard", "MDF", "HMR", "Particle board", "Kayu solid", "WPC", "PVC board", "Wall board"];

export default function Materials() {
  const [list, setList] = useState<Material[]>();
  const [prices, setPrices] = useState<Price[]>([]);
  const [edit, setEdit] = useState<Material | "new">();
  const [price, setPrice] = useState<{ key: string; name: string }>();
  const { busy, error, run } = useAction();
  const load = () => run(async () => {
    const [m, p] = await Promise.all([api.materials(), api.prices()]);
    setList(m); setPrices(p);
  });
  useEffect(() => { load(); }, []);
  return (
    <main className="mx-auto max-w-6xl p-4 lg:p-6">
      <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-xl font-semibold">Material dan harga</h1>
        <div className="flex gap-2">
          <Button disabled={busy} onClick={() => run(async () => { await api.addStarter(); await load(); })}>Tambah ukuran umum</Button>
          <Button kind="main" onClick={() => setEdit("new")}>Material baru</Button>
        </div>
      </div>
      <p className="mb-4 max-w-2xl text-mute">
        Isi tebal terukur dengan jangka sorong untuk setiap material yang dibeli. Semua ukuran komponen dihitung dari angka itu.
      </p>
      {error && <Notice>{error}</Notice>}
      {list?.length === 0 && (
        <p className="rounded-lg border border-line bg-white p-6 text-mute">
          Belum ada material. Pilih “Tambah ukuran umum” untuk daftar awal multipleks, MDF, blockboard, dan WPC tanpa harga.
        </p>
      )}
      {!!list?.length && (
        <div className="rounded-lg border border-line bg-white p-2">
          <Table head={["Nama", "Tebal nominal", "Tebal terukur", "Ukuran beli", "Kekakuan", "Harga terakhir", ""]}>
            {list.map((m) => {
              const p = prices.find((x) => x.item_key === `material:${m.id}`);
              return (
                <tr key={m.id}>
                  <td className="font-medium">{m.name}</td>
                  <td>{mm(m.nominal_thickness)} mm</td>
                  <td>{m.measured_thickness ? `${mm(m.measured_thickness)} mm` : <span className="text-warn">belum diukur</span>}</td>
                  <td className="whitespace-nowrap">{mm(m.stock_length)} × {mm(m.stock_width)} mm</td>
                  <td>{m.e_modulus ? <>{mm(m.e_modulus)} MPa{!m.properties_verified && <span className="text-mute"> (asumsi)</span>}</> : <span className="text-mute">tidak diketahui</span>}</td>
                  <td>{p ? <>{rupiah(p.amount)}<span className="block text-xs text-mute">{p.source}, {day(p.day)}</span></> : <span className="text-mute">belum ada</span>}</td>
                  <td className="text-right whitespace-nowrap">
                    <Button kind="quiet" onClick={() => setPrice({ key: `material:${m.id}`, name: m.name })}>Isi harga</Button>
                    <Button kind="quiet" onClick={() => setEdit(m)}>Ubah</Button>
                  </td>
                </tr>
              );
            })}
          </Table>
        </div>
      )}
      {edit && <Editor m={edit === "new" ? undefined : edit} onClose={() => setEdit(undefined)} onSaved={() => { setEdit(undefined); load(); }} />}
      {price && <PriceDialog itemKey={price.key} name={price.name} onClose={() => setPrice(undefined)} onSaved={() => { setPrice(undefined); load(); }} />}
    </main>
  );
}

function Editor({ m, onClose, onSaved }: { m?: Material; onClose: () => void; onSaved: () => void }) {
  const [v, setV] = useState<MaterialInput>(() => {
    if (!m) return BLANK;
    return Object.fromEntries(Object.keys(BLANK).map((k) => [k, m[k as keyof MaterialInput]])) as unknown as MaterialInput;
  });
  const { busy, error, run } = useAction();
  const set = (p: Partial<MaterialInput>) => setV((o) => ({ ...o, ...p }));
  return (
    <Dialog title={m ? "Ubah material" : "Material baru"} onClose={onClose}>
      <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); run(async () => { await api.saveMaterial(v, m?.id); onSaved(); }); }}>
        <Field label="Nama">{(id) => <input id={id} className={input} required value={v.name} onChange={(e) => set({ name: e.target.value })} />}</Field>
        <div className="grid grid-cols-2 gap-3">
          <Pick label="Jenis" value={v.category} onChange={(category) => set({ category })}
            options={[...new Set([...CATEGORIES, v.category])].map((c) => [c, c] as const)} />
          <Pick label="Dijual per" value={v.form} onChange={(form) => set({ form })} options={[["sheet", "Lembar"], ["strip", "Batang"]]} />
          <Num label="Tebal nominal" unit="mm" value={v.nominal_thickness} onChange={(x) => x && set({ nominal_thickness: x })} />
          <Num label="Tebal terukur" unit="mm" optional value={v.measured_thickness} onChange={(x) => set({ measured_thickness: x })} hint="Kosongkan bila belum diukur" />
          <Num label="Panjang beli" unit="mm" value={v.stock_length} onChange={(x) => x && set({ stock_length: x })} />
          <Num label="Lebar beli" unit="mm" value={v.stock_width} onChange={(x) => x && set({ stock_width: x })} />
          {v.form === "strip" && <Num label="Lebar efektif terpasang" unit="mm" optional value={v.cover_width} onChange={(x) => set({ cover_width: x })} />}
          <Num label="Kekakuan (MOE)" unit="MPa" optional value={v.e_modulus} onChange={(x) => set({ e_modulus: x })} hint="Dipakai untuk hitungan lendutan rak" />
        </div>
        <Tick label="Punya arah serat" checked={v.has_grain} onChange={(has_grain) => set({ has_grain })} />
        <Tick label="Kekakuan berasal dari data teknis produk yang saya beli" checked={v.properties_verified} onChange={(properties_verified) => set({ properties_verified })} />
        {m && <p className="text-xs text-mute">Perubahan hanya berlaku untuk revisi baru. Revisi yang sudah tersimpan tidak berubah.</p>}
        {error && <Notice>{error}</Notice>}
        <div className="flex justify-end gap-2">
          {m && <Button kind="quiet" className="mr-auto" onClick={() => run(async () => { await api.archiveMaterial(m.id); onSaved(); })}>Arsipkan</Button>}
          <Button onClick={onClose}>Batal</Button>
          <Button kind="main" type="submit" disabled={busy}>Simpan material</Button>
        </div>
      </form>
    </Dialog>
  );
}
