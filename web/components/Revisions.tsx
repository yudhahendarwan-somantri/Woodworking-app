"use client";
import { useEffect, useState } from "react";
import { api, type Comparison, type Version, type VersionSummary } from "@/lib/api";
import { day, mm } from "@/lib/design";
import { Button, Notice, Pick, Table, Tick, useAction, VersionBadge } from "./ui";

export default function Revisions({ v, all, onChange }: { v: Version; all: VersionSummary[]; onChange: (v: Version) => void }) {
  return (
    <div className="grid gap-8 xl:grid-cols-2">
      {v.status === "PRODUCTION_READY" ? <Documents v={v} /> : <Approve key={v.id} v={v} onChange={onChange} />}
      {all.length > 1 && <Compare key={`banding-${v.id}`} v={v} all={all} />}
    </div>
  );
}

function Documents({ v }: { v: Version }) {
  return (
    <section>
      <h2 className="mb-1 text-base font-semibold">Dokumen produksi R{v.number}</h2>
      <p className="mb-3 text-mute">Disetujui {day(v.approved_at!)}. Isi revisi dan dokumennya terkunci.</p>
      <div className="flex flex-wrap gap-2">
        {v.documents.map((d) => (
          <a key={d.kind} href={`/api/versions/${v.id}/documents/${d.kind}`} download={d.filename}
            className="rounded bg-ink px-3 py-1.5 font-medium text-white hover:bg-ink/85">Unduh {d.kind === "pdf" ? "PDF" : "Excel"}</a>
        ))}
      </div>
    </section>
  );
}

function Approve({ v, onChange }: { v: Version; onChange: (v: Version) => void }) {
  const [read, setRead] = useState<string[]>([]);
  const { busy, error, run } = useAction();
  const failed = v.checks.filter((c) => c.status === "FAIL");
  const issues = v.checks.filter((c) => c.status === "WARNING" || c.status === "NOT_VERIFIED");
  return (
    <section>
      <h2 className="mb-1 text-base font-semibold">Setujui R{v.number} untuk produksi</h2>
      {failed.length > 0 ? (
        <>
          <p className="mb-2 text-mute">Belum bisa disetujui. Perbaiki dulu di tab Desain, lalu simpan revisi baru:</p>
          <ul className="list-disc space-y-1 pl-5 text-bad">{failed.map((c) => <li key={c.name}>{c.name}: {c.message}</li>)}</ul>
        </>
      ) : (
        <>
          <p className="mb-3 text-mute">Persetujuan mengunci revisi ini dan membuat PDF serta Excel. Centang setiap hal yang sudah Anda tinjau.</p>
          <div className="mb-4 space-y-2">
            {issues.map((c) => (
              <Tick key={c.name} checked={read.includes(c.name)} label={<><span className="font-medium">{c.name}.</span> {c.message}</>}
                onChange={(on) => setRead(on ? [...read, c.name] : read.filter((x) => x !== c.name))} />
            ))}
          </div>
          {error && <Notice>{error}</Notice>}
          <Button kind="main" disabled={busy || issues.some((c) => !read.includes(c.name))}
            onClick={() => run(async () => onChange(await api.approve(v.id, read)))}>{busy ? "Membuat dokumen…" : `Setujui R${v.number}`}</Button>
        </>
      )}
    </section>
  );
}

function Compare({ v, all }: { v: Version; all: VersionSummary[] }) {
  const others = all.filter((x) => x.id !== v.id);
  const [other, setOther] = useState((others.findLast((x) => x.number < v.number) ?? others[0])!.id);
  const [d, setD] = useState<Comparison>();
  const { error, run } = useAction();
  useEffect(() => { run(async () => setD(await api.compare(other, v.id))); }, [other, v.id]);
  const size = (c: { code: string; quantity: number; cut_length: number; cut_width: number } | null) => (c ? `${c.code}: ${c.quantity} buah ${mm(c.cut_length)} × ${mm(c.cut_width)}` : "tidak ada");
  const qty = (b: { quantity: string; unit: string } | null) => (b ? `${mm(Number(b.quantity))} ${b.unit}` : "tidak ada");
  const parts = Object.entries(d?.components ?? {}), bom = Object.entries(d?.bom ?? {});
  return (
    <section>
      <h2 className="mb-2 text-base font-semibold">Dampak perubahan</h2>
      <div className="mb-3 max-w-60">
        <Pick label={`Bandingkan R${v.number} dengan`} value={other} onChange={setOther} options={others.map((x) => [x.id, `R${x.number}`] as const)} />
      </div>
      {error && <Notice>{error}</Notice>}
      {d && parts.length + bom.length === 0 && <p className="text-mute">Komponen dan kebutuhan bahan sama.</p>}
      {parts.length > 0 && (
        <Table head={["Komponen", "Sebelum", "Sesudah"]}>
          {parts.map(([name, c]) => <tr key={name}><td>{name}</td><td>{size(c.before)}</td><td>{size(c.after)}</td></tr>)}
        </Table>
      )}
      {bom.length > 0 && (
        <div className="mt-4">
          <Table head={["Bahan", "Sebelum", "Sesudah"]}>
            {bom.map(([k, b]) => <tr key={k}><td>{(b.after ?? b.before)!.name}</td><td>{qty(b.before)}</td><td>{qty(b.after)}</td></tr>)}
          </Table>
        </div>
      )}
      {d?.assembly_affected && <p className="mt-3 text-warn">Ada komponen yang berubah. Jangan memakai cutting list dan urutan rakit dari revisi lama.</p>}
    </section>
  );
}

export function VersionPicker({ all, value, onPick }: { all: VersionSummary[]; value?: string; onPick: (id: string) => void }) {
  const now = all.find((x) => x.id === value);
  return (
    <div className="flex items-center gap-2">
      <label className="sr-only" htmlFor="revisi">Revisi</label>
      <select id="revisi" value={value} onChange={(e) => onPick(e.target.value)} className="rounded border border-line bg-white px-2 py-1.5">
        {all.toReversed().map((x) => <option key={x.id} value={x.id}>R{x.number}, {day(x.created_at)}{x.note && `, ${x.note}`}</option>)}
      </select>
      {now && <VersionBadge s={now.status} />}
    </div>
  );
}
