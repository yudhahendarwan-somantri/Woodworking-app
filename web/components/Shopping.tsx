"use client";
import { useState } from "react";
import { api, type Expense, type ExpenseKind, type ShoppingLine, type Version } from "@/lib/api";
import { day, mm, rupiah, today } from "@/lib/design";
import { Button, Dialog, Field, input, Notice, Num, Pick, Table, Tick } from "./ui";
import { useExecution } from "./useExecution";

const KINDS: [ExpenseKind, string][] = [["transport", "Transportasi"], ["labor", "Upah"], ["cutting_service", "Jasa potong"],
  ["installation", "Pemasangan"], ["other", "Lain-lain"]];

export default function Shopping({ v, project, budget }: { v: Version; project: string; budget: number | null }) {
  const { data, busy, error, change } = useExecution(v.id);
  const [item, setItem] = useState<ShoppingLine>();
  const [spend, setSpend] = useState(false);
  if (!data) return error ? <Notice>{error}</Notice> : <p className="text-mute">Memuat…</p>;
  const open = data.shopping.filter((x) => Number(x.missing) > 0);
  const done = data.shopping.filter((x) => Number(x.missing) === 0);
  const log = [
    ...data.purchases.map((p) => ({ id: p.id, day: p.day, what: p.name, detail: `${p.packs}${p.pack_size > 1 ? ` × isi ${p.pack_size}` : ` ${p.unit}`}, ${p.source}`, amount: p.packs * p.pack_price, remove: () => api.deletePurchase(p.id) })),
    ...data.expenses.map((e) => ({ id: e.id, day: e.day, what: KINDS.find(([k]) => k === e.category)![1], detail: e.note, amount: e.amount, remove: () => api.deleteExpense(e.id) })),
  ].sort((a, b) => b.day.localeCompare(a.day));
  const c = data.cost;

  return (
    <div className="grid gap-8 xl:grid-cols-[minmax(0,1fr)_24rem]">
      <div className="min-w-0 space-y-8">
        {error && <Notice>{error}</Notice>}
        <section>
          <h2 className="text-base font-semibold">Masih harus dibeli untuk R{v.number}: {open.length} item</h2>
          {v.status !== "PRODUCTION_READY" && <p className="mt-1 text-warn">R{v.number} belum disetujui, jadi daftar ini masih bisa berubah.</p>}
          {open.length > 0
            ? <div className="mt-2"><Lines list={open} onBuy={setItem} /></div>
            : <p className="mt-2 text-ok">Semua kebutuhan sudah terbeli.</p>}
        </section>
        {done.length > 0 && (
          <section>
            <h2 className="mb-2 text-base font-semibold">Sudah cukup</h2>
            <Lines list={done} onBuy={setItem} />
          </section>
        )}
        <section>
          <div className="mb-2 flex items-center justify-between">
            <h2 className="text-base font-semibold">Catatan pengeluaran</h2>
            <Button onClick={() => setSpend(true)}>Catat biaya lain</Button>
          </div>
          {log.length === 0 ? <p className="text-mute">Belum ada. Pilih “Catat beli” pada barang di atas setelah Anda membelinya.</p> : (
            <Table head={["Tanggal", "Pengeluaran", "Rincian", "Jumlah", ""]} right={[3]}>
              {log.map((x) => (
                <tr key={x.id}>
                  <td className="whitespace-nowrap">{day(x.day)}</td><td className="font-medium">{x.what}</td><td className="text-mute">{x.detail}</td>
                  <td className="text-right whitespace-nowrap">{rupiah(x.amount)}</td>
                  <td className="text-right"><Button kind="quiet" disabled={busy} onClick={() => confirm(`Hapus catatan "${x.what}" ${rupiah(x.amount)}?`) && change(x.remove)}>Hapus</Button></td>
                </tr>
              ))}
            </Table>
          )}
        </section>
      </div>
      <section className="h-fit rounded-lg border border-line bg-white p-4">
        <h2 className="mb-2 text-base font-semibold">Rencana dan aktual</h2>
        <Table head={["", "Rencana", "Aktual"]} right={[1, 2]}>
          {c.rows.map((r) => (
            <tr key={r.name}>
              <td>{r.name}</td>
              <td className="text-right whitespace-nowrap">{r.complete ? rupiah(r.estimate) : <span className="text-warn">harga kurang</span>}</td>
              <td className="text-right whitespace-nowrap">{rupiah(r.actual)}</td>
            </tr>
          ))}
          <tr className="font-semibold">
            <td>Total</td>
            <td className="text-right whitespace-nowrap">{c.complete ? rupiah(c.estimate) : ""}</td>
            <td className="text-right whitespace-nowrap">{rupiah(c.actual)}</td>
          </tr>
        </Table>
        {c.complete && c.actual > c.estimate && <p className="mt-3 text-bad">Melewati rencana {rupiah(c.actual - c.estimate)}</p>}
        {budget !== null && (
          <p className={`mt-3 ${c.actual > budget ? "text-bad" : "text-mute"}`}>
            {c.actual > budget ? `Melewati anggaran ${rupiah(c.actual - budget)}` : `Anggaran tersisa ${rupiah(budget - c.actual)} dari ${rupiah(budget)}`}
          </p>
        )}
      </section>
      {item && <BuyDialog v={v} item={item} onClose={() => setItem(undefined)} onSave={(fn) => { setItem(undefined); change(fn); }} />}
      {spend && <SpendDialog onClose={() => setSpend(false)} onSave={(e) => { setSpend(false); change(() => api.addExpense(project, e)); }} />}
    </div>
  );
}

function Lines({ list, onBuy }: { list: ShoppingLine[]; onBuy: (x: ShoppingLine) => void }) {
  return (
    <Table head={["Item", "Kebutuhan", "Terbeli", "Kurang", ""]}>
      {list.map((x) => (
        <tr key={x.item_key}>
          <td><span className="font-medium">{x.name}</span><span className="block text-xs text-mute">{x.category}</span></td>
          <td className="whitespace-nowrap">{Number(x.need) ? `${mm(Number(x.need))} ${x.unit}` : <span className="text-warn">tidak dibutuhkan lagi</span>}</td>
          <td>{mm(Number(x.bought))}</td>
          <td className="whitespace-nowrap">
            {Number(x.missing) > 0 ? <span className="font-medium text-warn">{mm(Number(x.missing))} {x.unit}</span>
              : Number(x.extra) > 0 ? <span className="text-mute">lebih {mm(Number(x.extra))}</span> : ""}
          </td>
          <td className="text-right">{Number(x.need) > 0 && <Button kind="quiet" onClick={() => onBuy(x)}>Catat beli</Button>}</td>
        </tr>
      ))}
    </Table>
  );
}

function BuyDialog({ v, item, onClose, onSave }: { v: Version; item: ShoppingLine; onClose: () => void; onSave: (fn: () => Promise<unknown>) => void }) {
  const [pack, setPack] = useState(item.price?.pack_size ?? 1);
  const [packs, setPacks] = useState(Math.max(1, Math.ceil(Number(item.missing) / (item.price?.pack_size ?? 1))));
  const [price, setPrice] = useState<number | null>(item.price?.amount ?? null);
  const [source, setSource] = useState(item.price?.source ?? "");
  const [date, setDate] = useState(today);
  const [keep, setKeep] = useState(true);
  const got = packs * pack, short = Number(item.missing) - got;
  return (
    <Dialog title={`Beli ${item.name}`} onClose={onClose}>
      <form className="space-y-4" onSubmit={(e) => {
        e.preventDefault();
        if (price !== null && source.trim())
          onSave(() => api.buy(v.id, { item_key: item.item_key, packs, pack_size: pack, pack_price: price, source: source.trim(), day: date, save_price: keep }));
      }}>
        <div className="grid grid-cols-2 gap-3">
          <Num label="Jumlah kemasan" integer min={1} value={packs} onChange={(x) => x && setPacks(x)} />
          <Num label="Isi per kemasan" unit={item.unit} integer min={1} value={pack} onChange={(x) => x && setPack(x)}
            hint={item.category === "Finishing" ? "Luas yang tertutup satu kaleng" : "Isi 1 bila dibeli satuan"} />
          <Num label="Harga per kemasan" unit="Rp" integer optional value={price} onChange={setPrice} />
          <Field label="Tanggal">{(id) => <input id={id} type="date" required className={input} value={date} onChange={(e) => setDate(e.target.value)} />}</Field>
        </div>
        <Field label="Toko">{(id) => <input id={id} className={input} value={source} onChange={(e) => setSource(e.target.value)} />}</Field>
        <p>
          Mendapat {got} {item.unit}{price !== null && `, total ${rupiah(price * packs)}`}.{" "}
          {short > 0 ? <span className="text-warn">Masih kurang {mm(short)} {item.unit}.</span> : <span className="text-ok">Cukup untuk R{v.number}.</span>}
        </p>
        <Tick label="Pakai juga sebagai harga terbaru" checked={keep} onChange={setKeep} />
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>Batal</Button>
          <Button kind="main" type="submit" disabled={price === null || !source.trim()}>Simpan pembelian</Button>
        </div>
      </form>
    </Dialog>
  );
}

function SpendDialog({ onClose, onSave }: { onClose: () => void; onSave: (e: Omit<Expense, "id">) => void }) {
  const [category, setCategory] = useState<ExpenseKind>("transport");
  const [amount, setAmount] = useState<number | null>(null);
  const [note, setNote] = useState("");
  const [date, setDate] = useState(today);
  return (
    <Dialog title="Catat biaya lain" onClose={onClose}>
      <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); if (amount) onSave({ category, amount, note: note.trim(), day: date }); }}>
        <div className="grid grid-cols-2 gap-3">
          <Pick label="Jenis" value={category} options={KINDS} onChange={setCategory} />
          <Num label="Jumlah" unit="Rp" integer optional value={amount} onChange={setAmount} />
        </div>
        <Field label="Tanggal">{(id) => <input id={id} type="date" required className={input} value={date} onChange={(e) => setDate(e.target.value)} />}</Field>
        <Field label="Keterangan" hint="Misalnya lem, amplas, atau ongkos kirim">{(id) => <input id={id} className={input} maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />}</Field>
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>Batal</Button>
          <Button kind="main" type="submit" disabled={!amount}>Simpan biaya</Button>
        </div>
      </form>
    </Dialog>
  );
}
