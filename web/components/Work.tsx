"use client";
import { useState } from "react";
import { api, type Execution, type Task, type TaskInput, type Version } from "@/lib/api";
import { day, mm } from "@/lib/design";
import { SheetDrawing } from "./Cutting";
import { Button, Dialog, Field, input, Notice, Num } from "./ui";
import { useExecution } from "./useExecution";

type Change = (fn: () => Promise<unknown>) => void;

export default function Work({ v, project }: { v: Version; project: string }) {
  const { data, busy, error, change } = useExecution(v.id);
  if (!data) return error ? <Notice>{error}</Notice> : <p className="text-mute">Memuat…</p>;
  return (
    <div className="grid gap-8 xl:grid-cols-[26rem_minmax(0,1fr)]">
      <div className="min-w-0">
        {error && <div className="mb-4"><Notice>{error}</Notice></div>}
        <Tasks tasks={data.tasks} project={project} busy={busy} change={change} />
      </div>
      <div className="min-w-0 space-y-8">
        {(data.reused.length > 0 || data.unused.length > 0) && <Leftover d={data} v={v} />}
        <Sheets d={data} v={v} busy={busy} change={change} />
      </div>
    </div>
  );
}

const asInput = (t: Task): TaskInput => ({ name: t.name, done: !!t.done_at, estimated_hours: t.estimated_hours, actual_hours: t.actual_hours, note: t.note });

function Tasks({ tasks, project, busy, change }: { tasks: Task[]; project: string; busy: boolean; change: Change }) {
  const [edit, setEdit] = useState<Task | "new">();
  const done = tasks.filter((t) => t.done_at).length;
  const sum = (k: "estimated_hours" | "actual_hours") => tasks.reduce((a, t) => a + (t[k] ?? 0), 0);
  const move = (i: number, by: number) => {
    const ids = tasks.map((t) => t.id);
    [ids[i], ids[i + by]] = [ids[i + by]!, ids[i]!];
    change(() => api.orderTasks(project, ids));
  };
  return (
    <section>
      <div className="mb-2 flex items-center justify-between">
        <h2 className="text-base font-semibold">Tahapan: {done} dari {tasks.length} selesai</h2>
        <Button onClick={() => setEdit("new")}>Tambah tahap</Button>
      </div>
      <progress className="mb-2 h-1.5 w-full accent-ok" value={done} max={tasks.length || 1} aria-label="Tahapan selesai" />
      <ol className="divide-y divide-line rounded-lg border border-line bg-white">
        {tasks.map((t, i) => (
          <li key={t.id} className="flex items-start gap-3 px-3 py-2">
            <input type="checkbox" className="mt-0.5 size-4 accent-ink" aria-label={`Selesai: ${t.name}`} checked={!!t.done_at} disabled={busy}
              onChange={(e) => change(() => api.saveTask(t.id, { ...asInput(t), done: e.target.checked }))} />
            <button className="min-w-0 flex-1 text-left" onClick={() => setEdit(t)}>
              <span className={t.done_at ? "text-mute" : "font-medium"}>{t.name}</span>
              <span className="block text-xs text-mute">
                {[t.done_at && `selesai ${day(t.done_at)}`, t.estimated_hours !== null && `rencana ${mm(t.estimated_hours)} jam`,
                  t.actual_hours !== null && `aktual ${mm(t.actual_hours)} jam`, t.note].filter(Boolean).join(", ")}
              </span>
            </button>
            <span className="flex">
              <Arrow label={`Naikkan ${t.name}`} off={busy || i === 0} onClick={() => move(i, -1)}>↑</Arrow>
              <Arrow label={`Turunkan ${t.name}`} off={busy || i === tasks.length - 1} onClick={() => move(i, 1)}>↓</Arrow>
            </span>
          </li>
        ))}
      </ol>
      {(sum("estimated_hours") > 0 || sum("actual_hours") > 0) && (
        <p className="mt-2 text-mute">Total rencana {mm(sum("estimated_hours"))} jam, aktual {mm(sum("actual_hours"))} jam.</p>
      )}
      {edit && <TaskDialog t={edit === "new" ? undefined : edit} onClose={() => setEdit(undefined)}
        onSave={(x) => { const t = edit; setEdit(undefined); change(() => (t === "new" ? api.addTask(project, x) : api.saveTask(t.id, x))); }}
        onDelete={() => { const t = edit as Task; setEdit(undefined); change(() => api.deleteTask(t.id)); }} />}
    </section>
  );
}

const Arrow = ({ label, off, onClick, children }: { label: string; off: boolean; onClick: () => void; children: string }) =>
  <button aria-label={label} disabled={off} onClick={onClick} className="rounded px-1.5 text-mute hover:bg-bench hover:text-ink disabled:opacity-25">{children}</button>;

function TaskDialog({ t, onClose, onSave, onDelete }: { t?: Task; onClose: () => void; onSave: (x: TaskInput) => void; onDelete: () => void }) {
  const [x, setX] = useState<TaskInput>(t ? asInput(t) : { name: "", done: false, estimated_hours: null, actual_hours: null, note: "" });
  const set = (p: Partial<TaskInput>) => setX({ ...x, ...p });
  return (
    <Dialog title={t ? "Ubah tahap" : "Tahap baru"} onClose={onClose}>
      <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); if (x.name.trim()) onSave({ ...x, name: x.name.trim() }); }}>
        <Field label="Nama tahap">{(id) => <input id={id} className={input} maxLength={120} value={x.name} onChange={(e) => set({ name: e.target.value })} />}</Field>
        <div className="grid grid-cols-2 gap-3">
          <Num label="Rencana" unit="jam" optional value={x.estimated_hours} onChange={(n) => set({ estimated_hours: n })} />
          <Num label="Aktual" unit="jam" optional value={x.actual_hours} onChange={(n) => set({ actual_hours: n })} />
        </div>
        <Field label="Catatan">{(id) => <textarea id={id} rows={3} maxLength={2000} className={input} value={x.note} onChange={(e) => set({ note: e.target.value })} />}</Field>
        <div className="flex justify-end gap-2">
          {t && <Button kind="quiet" className="mr-auto" onClick={onDelete}>Hapus tahap</Button>}
          <Button onClick={onClose}>Batal</Button>
          <Button kind="main" type="submit" disabled={!x.name.trim()}>Simpan tahap</Button>
        </div>
      </form>
    </Dialog>
  );
}

function Leftover({ d, v }: { d: Execution; v: Version }) {
  return (
    <section className="rounded-lg border border-line bg-white p-4">
      <h2 className="mb-2 text-base font-semibold">Panel dari revisi sebelumnya</h2>
      {d.reused.length > 0 && (
        <>
          <p>Ukurannya sama persis, jadi bisa dipakai di R{v.number}. Periksa lubang bornya dulu:</p>
          <ul className="mt-1 mb-3 list-disc pl-5">{d.reused.map((r) => <li key={r.code}>{r.quantity} × {r.name} ({r.code}), {mm(r.length)} × {mm(r.width)} mm</li>)}</ul>
        </>
      )}
      {d.unused.length > 0 && (
        <>
          <p className="text-warn">Tidak cocok dengan R{v.number}. Simpan sebagai sisa:</p>
          <ul className="mt-1 list-disc pl-5">{d.unused.map((r, i) => <li key={i}>{r.name}, {mm(r.length)} × {mm(r.width)} mm, {r.material}</li>)}</ul>
        </>
      )}
      <p className="mt-3 text-xs text-mute">Panel yang lebih besar dan sisa lembaran belum dihitung sebagai bahan, jadi kebutuhan lembar di bawah bisa lebih banyak dari yang perlu. Sebaliknya, edge banding yang sudah menempel di panel yang tidak cocok masih dianggap tersedia di tab Belanja, jadi periksa sisanya sebelum mengandalkan daftar itu.</p>
    </section>
  );
}

function Sheets({ d, v, busy, change }: { d: Execution; v: Version; busy: boolean; change: Change }) {
  const stock = (key: string) => Object.values(v.materials).find((m) => m.key === key)!;
  return (
    <section className="space-y-6">
      <div>
        <h2 className="text-base font-semibold">Pemotongan R{v.number}</h2>
        {d.cut_blocked ? <p className="text-warn">{d.cut_blocked}</p>
          : <p className="text-mute">Tandai setiap lembar setelah dipotong. Bila desain direvisi, panel yang sudah ada diperhitungkan.</p>}
        {d.plan.length === 0 && <p className="mt-2 text-ok">Semua panel sudah tersedia, tidak ada yang perlu dipotong.</p>}
      </div>
      {d.plan.map((j) => (
        <div key={j.material_key}>
          <h3 className="mb-2 font-semibold">{j.name}: {j.sheets.filter((s) => s.cut_id).length} dari {j.sheets.length} {j.form === "sheet" ? "lembar" : "batang"} dipotong</h3>
          <div className="grid gap-4 lg:grid-cols-2">
            {j.sheets.map((s) => (
              <div key={s.sheet_no} className={`rounded-lg border bg-white p-3 ${s.cut_id ? "border-ok/50" : "border-line"}`}>
                <div className="mb-2 flex items-center justify-between gap-2">
                  <span className="font-medium">{j.form === "sheet" ? "Lembar" : "Batang"} {s.sheet_no}{s.cut_at && <span className="font-normal text-ok">, dipotong {day(s.cut_at)}</span>}</span>
                  {s.cut_id
                    ? <Button kind="quiet" disabled={busy} onClick={() => change(() => api.undoCut(s.cut_id!))}>Batalkan</Button>
                    : <Button disabled={busy || !!d.cut_blocked} onClick={() => change(() => api.markCut(v.id, { material_key: j.material_key, sheet_no: s.sheet_no }))}>Sudah dipotong</Button>}
                </div>
                {j.form === "sheet"
                  ? <div className={s.cut_id ? "opacity-50" : ""}><SheetDrawing sheet={s} length={stock(j.material_key).stock_length} width={stock(j.material_key).stock_width} /></div>
                  : <p>{s.placements.map((p) => `${p.code} ${mm(p.length)}`).join(", ")}. Sisa {mm(s.offcuts[0]?.[2] ?? 0)} mm.</p>}
              </div>
            ))}
          </div>
        </div>
      ))}
    </section>
  );
}
