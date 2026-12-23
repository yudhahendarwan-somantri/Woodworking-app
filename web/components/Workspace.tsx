"use client";
import dynamic from "next/dynamic";
import { useCallback, useEffect, useMemo, useState } from "react";
import { api, type Check, type Material, type Part, type Preview, type Project, type Version } from "@/lib/api";
import { mm, newParams, newSettings, suggestMaterials } from "@/lib/design";
import Bom from "./Bom";
import Cutting from "./Cutting";
import ParamsForm, { type Draft } from "./ParamsForm";
import Revisions, { VersionPicker } from "./Revisions";
import Shopping from "./Shopping";
import { Button, CheckStatus, input, Notice, Table, Tick, useAction } from "./ui";
import Work from "./Work";

const Viewer3D = dynamic(() => import("./Viewer3D"), { ssr: false });
const TABS = [["design", "Desain"], ["cutting", "Pola potong"], ["bom", "BOM dan biaya"], ["revisions", "Persetujuan dan revisi"], ["shopping", "Belanja"], ["work", "Pengerjaan"]] as const;
type Tab = (typeof TABS)[number][0];

const draftOf = (v: Version, all: Material[]): Draft => {
  const roles = Object.fromEntries(Object.entries(v.materials).map(([r, m]) => [r, m.key]));
  return { params: v.params, materials: suggestMaterials(v.params, roles, all), settings: v.settings };
};

export default function Workspace({ id }: { id: string }) {
  const [project, setProject] = useState<Project>();
  const [materials, setMaterials] = useState<Material[]>([]);
  const [version, setVersion] = useState<Version>();
  const [draft, setDraft] = useState<Draft>();
  const [tab, setTab] = useState<Tab>("design");
  const [note, setNote] = useState("");
  const { busy, error, run } = useAction();

  const refresh = useCallback(async () => {
    const p = (await api.projects()).find((x) => x.id === id);
    if (!p) throw new Error("Proyek ini tidak ditemukan atau sudah diarsipkan.");
    setProject(p);
    return p;
  }, [id]);
  const open = useCallback(async (vid: string, all: Material[]) => {
    const v = await api.version(vid);
    setVersion(v);
    setDraft(draftOf(v, all));
  }, []);

  useEffect(() => {
    run(async () => {
      const [p, m] = await Promise.all([refresh(), api.materials()]);
      setMaterials(m);
      const last = p.versions.at(-1);
      if (last) return open(last.id, m);
      const kept = sessionStorage.getItem(`draf:${id}`);
      const params = kept ? JSON.parse(kept) : newParams("cabinet", 800, 1800, 300);
      setDraft({ params, materials: suggestMaterials(params, {}, m), settings: newSettings() });
    });
  }, [id, open, refresh]);

  const dirty = useMemo(() => !version || JSON.stringify(draft) !== JSON.stringify(draftOf(version, materials)), [draft, version, materials]);
  useEffect(() => {
    if (!dirty || !version) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    addEventListener("beforeunload", warn);
    return () => removeEventListener("beforeunload", warn);
  }, [dirty, version]);

  if (!project || !draft) return <main className="p-6">{error ? <Notice>{error}</Notice> : <p className="text-mute">Memuat…</p>}</main>;
  const next = (project.versions.at(-1)?.number ?? 0) + 1;
  const save = () => run(async () => {
    const v = await api.addVersion(id, { ...draft, note });
    sessionStorage.removeItem(`draf:${id}`);
    setVersion(v); setDraft(draftOf(v, materials)); setNote("");
    await refresh();
  });
  const update = (v: Version) => { setVersion(v); run(refresh); };

  return (
    <main>
      <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-b border-line bg-white px-4 py-3 lg:px-6">
        <h1 className="text-lg font-semibold">{project.name}</h1>
        {version && <VersionPicker all={project.versions} value={version.id} onPick={(v) => {
          if (!dirty || confirm("Perubahan yang belum disimpan akan hilang. Lanjutkan?")) run(() => open(v, materials));
        }} />}
        <div className="ml-auto flex items-center gap-2">
          {dirty && version && <span className="whitespace-nowrap text-warn">Belum disimpan</span>}
          <input aria-label="Catatan revisi" placeholder="Catatan revisi" className={`${input} w-44 max-sm:hidden`} value={note} onChange={(e) => setNote(e.target.value)} />
          <Button kind="main" disabled={busy} onClick={save}>{busy ? "Menghitung…" : `Simpan sebagai R${next}`}</Button>
        </div>
      </div>
      <div role="tablist" aria-label="Bagian proyek" className="flex gap-5 overflow-x-auto border-b border-line bg-white px-4 lg:px-6">
        {TABS.map(([k, t]) => (
          <button key={k} role="tab" aria-selected={tab === k} disabled={k !== "design" && !version} onClick={() => setTab(k)}
            className={`border-b-2 py-2.5 whitespace-nowrap disabled:opacity-40 ${tab === k ? "border-ink font-semibold" : "border-transparent text-mute hover:text-ink"}`}>{t}</button>
        ))}
      </div>
      {error && <div className="p-4 pb-0"><Notice>{error}</Notice></div>}
      {tab === "design" ? <Design draft={draft} materials={materials} onChange={setDraft} /> : version && (
        <div role="tabpanel" className="p-4 lg:p-6">
          {dirty && <p className="mb-4 text-warn">Halaman ini menampilkan R{version.number}. Perubahan desain Anda baru dihitung setelah disimpan.</p>}
          {tab === "cutting" && <Cutting v={version} />}
          {tab === "bom" && <Bom v={version} budget={project.budget} onChange={update} />}
          {tab === "shopping" && <Shopping key={version.id} v={version} project={id} budget={project.budget} />}
          {tab === "work" && <Work key={version.id} v={version} project={id} />}
          {tab === "revisions" && <Revisions v={version} all={project.versions} onChange={update} />}
        </div>
      )}
    </main>
  );
}

function Design({ draft, materials, onChange }: { draft: Draft; materials: Material[]; onChange: (d: Draft) => void }) {
  const [view, setView] = useState<Preview>();
  const [error, setError] = useState("");
  const [selected, setSelected] = useState<string>();
  const [hide, setHide] = useState(false);
  const change = (d: Draft) => onChange({ ...d, materials: suggestMaterials(d.params, d.materials, materials) });

  useEffect(() => {
    const stop = new AbortController();
    const t = setTimeout(async () => {
      try {
        setView(await api.preview({ params: draft.params, materials: draft.materials, trim: draft.settings.trim }, stop.signal));
        setError("");
      } catch (e) {
        if (!stop.signal.aborted) setError((e as Error).message);
      }
    }, 200);
    return () => { clearTimeout(t); stop.abort(); };
  }, [draft]);

  const part = view?.components.find((c) => c.code === selected);
  const fronts = view?.components.some((c) => c.group === "front");
  return (
    <div className="grid lg:grid-cols-[19rem_minmax(0,1fr)_19rem]">
      <aside aria-label="Parameter desain" className="border-line bg-white px-4 pb-6 max-lg:order-2 max-lg:border-t lg:h-[calc(100dvh-9.5rem)] lg:overflow-y-auto lg:border-r">
        {materials.length === 0 && (
          <p className="mt-4 text-warn">Belum ada material. <a className="underline" href="#/material">Tambahkan material</a> dulu supaya desain bisa dihitung.</p>
        )}
        <ParamsForm draft={draft} materials={materials} onChange={change} />
      </aside>
      <div className="min-w-0 max-lg:order-1 lg:h-[calc(100dvh-9.5rem)] lg:overflow-y-auto">
        {error && <div className="p-4"><Notice>{error}{view && " Gambar di bawah masih desain sebelumnya."}</Notice></div>}
        {view && (
          <>
            <div className={`relative h-[clamp(18rem,56dvh,40rem)] ${error ? "opacity-40" : ""}`}>
              <Viewer3D design={view} selected={selected} onSelect={setSelected} hideFronts={hide} />
              <p className="pointer-events-none absolute top-3 left-4 text-mute max-sm:top-9">{mm(view.width)} × {mm(view.height)} × {mm(view.depth)} mm</p>
              {fronts && <div className="absolute top-3 right-4"><Tick label="Sembunyikan pintu dan laci" checked={hide} onChange={setHide} /></div>}
            </div>
            <div className="border-t border-line bg-white p-2">
              <Table head={["Kode", "Komponen", "Jumlah", "Ukuran jadi (mm)", "Material"]}>
                {view.components.map((c) => (
                  <tr key={c.code} onClick={() => setSelected(c.code === selected ? undefined : c.code)}
                    className={`cursor-pointer ${c.code === selected ? "bg-pick/10" : "hover:bg-bench"}`}>
                    <td><button className="font-medium" aria-pressed={c.code === selected}>{c.code}</button></td><td>{c.name}</td><td>{c.quantity}</td>
                    <td className="whitespace-nowrap">{mm(c.length)} × {mm(c.width)} × {mm(c.thickness)}</td><td>{c.material}</td>
                  </tr>
                ))}
              </Table>
            </div>
          </>
        )}
      </div>
      <aside aria-label="Pemeriksaan" className="border-line bg-white p-4 max-lg:order-3 max-lg:border-t lg:h-[calc(100dvh-9.5rem)] lg:overflow-y-auto lg:border-l">
        {part && <PartInfo c={part} />}
        {view && <Checks list={view.checks} />}
      </aside>
    </div>
  );
}

function PartInfo({ c }: { c: Part }) {
  const b = c.banding;
  const sides = [b.l1 && "L1", b.l2 && "L2", b.w1 && "W1", b.w2 && "W2"].filter(Boolean).join(", ");
  const rows = [["Jumlah", c.quantity], ["Ukuran jadi", `${mm(c.length)} × ${mm(c.width)} mm`], ["Ukuran potong", `${mm(c.cut_length)} × ${mm(c.cut_width)} mm`],
    ["Tebal", `${mm(c.thickness)} mm`], ["Material", c.material], ["Serat", c.grain_locked ? "Ikut sisi panjang" : "Bebas"], ["Edge banding", sides || "Tidak ada"]];
  return (
    <section className="mb-6 rounded-lg border border-pick/40 p-3">
      <h2 className="mb-2 font-semibold">{c.code} {c.name}</h2>
      <dl className="space-y-1">{rows.map(([k, v]) => <div key={k} className="flex justify-between gap-3"><dt className="text-mute">{k}</dt><dd className="text-right">{v}</dd></div>)}</dl>
    </section>
  );
}

const ORDER = { FAIL: 0, WARNING: 1, NOT_VERIFIED: 2, PASS: 3 };
function Checks({ list }: { list: Check[] }) {
  const sorted = [...list].sort((a, b) => ORDER[a.status] - ORDER[b.status]);
  return (
    <section>
      <h2 className="mb-2 text-base font-semibold">Pemeriksaan teknik</h2>
      <ul className="divide-y divide-line">
        {sorted.map((c) => (
          <li key={c.name} className="py-2">
            <div className="flex justify-between gap-2"><span className="font-medium">{c.name}</span><CheckStatus s={c.status} /></div>
            <p className="text-mute">{c.message}{c.basis === "estimated" && <span className="text-xs"> (memakai asumsi)</span>}</p>
          </li>
        ))}
      </ul>
    </section>
  );
}
