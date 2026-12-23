"use client";
import { useEffect, useState } from "react";
import { api, type Params, type Project } from "@/lib/api";
import { mm, newParams, rupiah, TEMPLATES } from "@/lib/design";
import { Button, Dialog, Field, input, Notice, Num, Pick, useAction, VersionBadge } from "./ui";

export default function Projects() {
  const [list, setList] = useState<Project[]>();
  const [adding, setAdding] = useState(false);
  const { error, run } = useAction();
  const load = () => run(async () => setList(await api.projects()));
  useEffect(() => { load(); }, []);
  return (
    <main className="mx-auto max-w-5xl p-4 lg:p-6">
      <div className="mb-4 flex items-center justify-between">
        <h1 className="text-xl font-semibold">Proyek</h1>
        <Button kind="main" onClick={() => setAdding(true)}>Proyek baru</Button>
      </div>
      {error && <Notice>{error}</Notice>}
      {list?.length === 0 && (
        <p className="rounded-lg border border-line bg-white p-6 text-mute">
          Belum ada proyek. Buat proyek pertama dengan jenis furnitur dan ukuran luarnya.
        </p>
      )}
      <ul className="space-y-2">
        {list?.map((p) => {
          const v = p.versions.at(-1);
          const size = v && [v.params.width, v.params.height, "depth" in v.params ? v.params.depth : v.params.console_depth];
          return (
            <li key={p.id} className="flex flex-wrap items-center gap-x-6 gap-y-1 rounded-lg border border-line bg-white px-4 py-3">
              <a href={`#/proyek/${p.id}`} className="min-w-48 flex-1 font-semibold hover:underline">{p.name}</a>
              {v && size ? (
                <>
                  <span className="text-mute">{size.map(mm).join(" × ")} mm</span>
                  <span>R{v.number} <VersionBadge s={v.status} /></span>
                  <span className="text-mute">
                    {v.cost.missing.length ? `${v.cost.missing.length} harga belum diisi` : rupiah(v.cost.total)}
                    {p.budget ? ` dari ${rupiah(p.budget)}` : ""}
                  </span>
                  <span className="text-mute">{p.tasks_done} dari {p.tasks_total} tahap</span>
                </>
              ) : <span className="text-mute">Belum ada revisi tersimpan</span>}
              <Button kind="quiet" onClick={() => confirm(`Arsipkan "${p.name}"? Datanya tetap tersimpan.`)
                && run(async () => { await api.archiveProject(p.id); await load(); })}>Arsipkan</Button>
            </li>
          );
        })}
      </ul>
      {adding && <NewProject onClose={() => setAdding(false)} />}
    </main>
  );
}

function NewProject({ onClose }: { onClose: () => void }) {
  const [name, setName] = useState("");
  const [template, setTemplate] = useState<Params["template"]>("cabinet");
  const [size, setSize] = useState<{ w: number | null; h: number | null; d: number | null }>({ w: null, h: null, d: null });
  const [budget, setBudget] = useState<number | null>(null);
  const { busy, error, run } = useAction();
  const { w, h, d } = size;
  const ready = name.trim() && w && h && d;
  const create = () => run(async () => {
    if (!w || !h || !d) return;
    const p = await api.addProject({ name: name.trim(), budget });
    // Rancangan awal dititipkan sampai revisi pertama disimpan.
    sessionStorage.setItem(`draf:${p.id}`, JSON.stringify(newParams(template, w, h, d)));
    location.hash = `/proyek/${p.id}`;
  });
  return (
    <Dialog title="Proyek baru" onClose={onClose}>
      <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); if (ready) create(); }}>
        <Field label="Nama">{(id) => <input id={id} className={input} value={name} autoFocus maxLength={120} onChange={(e) => setName(e.target.value)} />}</Field>
        <Pick label="Jenis furnitur" value={template} onChange={setTemplate}
          options={Object.entries(TEMPLATES) as [Params["template"], string][]} />
        <div className="grid grid-cols-3 gap-3">
          <Num label="Lebar" unit="mm" optional value={w} onChange={(v) => setSize({ ...size, w: v })} hint={w ? `${mm(w / 10)} cm` : undefined} />
          <Num label="Tinggi" unit="mm" optional value={h} onChange={(v) => setSize({ ...size, h: v })} hint={h ? `${mm(h / 10)} cm` : undefined} />
          <Num label={template === "tv_wall" ? "Kedalaman konsol" : "Kedalaman"} unit="mm" optional value={d} onChange={(v) => setSize({ ...size, d: v })} hint={d ? `${mm(d / 10)} cm` : undefined} />
        </div>
        <Num label="Anggaran (boleh kosong)" unit="Rp" optional integer value={budget} onChange={setBudget} />
        {error && <Notice>{error}</Notice>}
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>Batal</Button>
          <Button kind="main" type="submit" disabled={!ready || busy}>Buat proyek</Button>
        </div>
      </form>
    </Dialog>
  );
}
