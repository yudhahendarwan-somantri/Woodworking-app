"use client";
import { useState } from "react";
import { api, type BomItem, type Version } from "@/lib/api";
import { day, mm, rupiah } from "@/lib/design";
import { PriceDialog } from "./PriceDialog";
import { Button, Notice, Table, useAction } from "./ui";

export default function Bom({ v, budget, onChange }: { v: Version; budget: number | null; onChange: (v: Version) => void }) {
  const [item, setItem] = useState<BomItem>();
  const { busy, error, run } = useAction();
  const locked = v.status === "PRODUCTION_READY";
  const reprice = () => run(async () => onChange(await api.reprice(v.id)));
  const s = v.settings, c = v.cost;
  const rows: [string, number][] = [
    ["Material, hardware, finishing", c.goods], ["Upah", s.labor], ["Transportasi", s.transport],
    ["Jasa potong", s.cutting_service], ["Pemasangan", s.installation], [`Cadangan ${mm(Number(s.contingency_percent))}%`, c.contingency],
  ];
  return (
    <div className="grid gap-6 xl:grid-cols-[1fr_20rem]">
      <section className="min-w-0">
        <div className="mb-2 flex items-center justify-between">
          <h2 className="text-base font-semibold">Kebutuhan bahan</h2>
          {!locked && <Button disabled={busy} onClick={reprice}>Pakai harga terbaru</Button>}
        </div>
        {error && <Notice>{error}</Notice>}
        <Table head={["Item", "Kebutuhan", "Beli", "Harga", "Subtotal", "Dipakai di"]} right={[4]}>
          {v.bom.map((b) => (
            <tr key={b.id}>
              <td><span className="font-medium">{b.name}</span><span className="block text-xs text-mute">{b.category}{b.basis === "estimated" && ", jumlah perkiraan"}</span></td>
              <td className="whitespace-nowrap">{mm(Number(b.quantity))} {b.unit}</td>
              <td className="whitespace-nowrap">{b.price ? `${b.buy_quantity}${b.price.pack_size > 1 ? ` × isi ${b.price.pack_size}` : ""}` : ""}</td>
              <td>
                {b.price
                  ? <>{rupiah(b.price.amount)}<span className="block text-xs text-mute">{b.price.basis === "estimated" ? "perkiraan, " : ""}{b.price.source}, {day(b.price.day)}</span></>
                  : <span className="block text-warn">belum diisi</span>}
                {!locked && <Button kind="quiet" className="-ml-3" onClick={() => setItem(b)}>{b.price ? "Ganti" : "Isi harga"}</Button>}
              </td>
              <td className="text-right whitespace-nowrap">{b.total === null ? "" : rupiah(b.total)}</td>
              <td className="max-w-56 text-xs text-mute">{b.sources.join(", ")}</td>
            </tr>
          ))}
        </Table>
      </section>
      <section className="h-fit rounded-lg border border-line bg-white p-4">
        <h2 className="mb-3 text-base font-semibold">Biaya</h2>
        <dl className="space-y-1.5">
          {rows.map(([k, x]) => <div key={k} className="flex justify-between gap-4"><dt className="text-mute">{k}</dt><dd>{rupiah(x)}</dd></div>)}
          <div className="flex justify-between gap-4 border-t border-ink pt-2 font-semibold">
            <dt>{c.missing.length ? "Total sementara" : "Total"}</dt><dd>{rupiah(c.total)}</dd>
          </div>
        </dl>
        {c.missing.length > 0 && <p className="mt-3 text-warn">{c.missing.length} item belum punya harga, jadi total sebenarnya lebih tinggi.</p>}
        {budget !== null && c.missing.length === 0 && (
          <p className={`mt-3 ${c.total > budget ? "text-bad" : "text-ok"}`}>
            {c.total > budget ? `Melewati anggaran ${rupiah(c.total - budget)}` : `Sisa anggaran ${rupiah(budget - c.total)}`}
          </p>
        )}
        <p className="mt-3 text-xs text-mute">Sisa potongan sudah termasuk di jumlah lembar, jadi tidak ditambah lagi sebagai waste.</p>
      </section>
      {item && <PriceDialog itemKey={item.item_key} name={item.name} unit={item.unit} onClose={() => setItem(undefined)} onSaved={() => { setItem(undefined); reprice(); }} />}
    </div>
  );
}
