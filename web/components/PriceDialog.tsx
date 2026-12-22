"use client";
import { useState } from "react";
import { api } from "@/lib/api";
import { Button, Dialog, Field, input, Notice, Num, Pick, useAction } from "./ui";

const today = () => {
  const d = new Date();
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
};

export function PriceDialog({ itemKey, name, unit, onClose, onSaved }: {
  itemKey: string; name: string; unit?: string; onClose: () => void; onSaved: () => void;
}) {
  const [amount, setAmount] = useState<number | null>(null);
  const [pack, setPack] = useState(1);
  const [source, setSource] = useState("");
  const [date, setDate] = useState(today);
  const [basis, setBasis] = useState<"verified" | "estimated">("verified");
  const { busy, error, run } = useAction();
  const ready = amount && source.trim() && date;
  return (
    <Dialog title={`Harga ${name}`} onClose={onClose}>
      <form className="space-y-4" onSubmit={(e) => {
        e.preventDefault();
        if (amount) run(async () => { await api.addPrice({ item_key: itemKey, amount, pack_size: pack, source: source.trim(), day: date, basis }); onSaved(); });
      }}>
        <div className="grid grid-cols-2 gap-3">
          <Num label="Harga per kemasan" unit="Rp" optional integer value={amount} onChange={setAmount} />
          <Num label="Isi per kemasan" unit={unit} integer min={1} value={pack} onChange={(v) => v && setPack(v)} hint="Isi 1 bila dibeli satuan" />
          <Field label="Tanggal harga">{(id) => <input id={id} type="date" className={input} value={date} onChange={(e) => setDate(e.target.value)} />}</Field>
          <Pick label="Kepastian" value={basis} onChange={setBasis} options={[["verified", "Dari nota atau penawaran"], ["estimated", "Perkiraan saya"]]} />
        </div>
        <Field label="Toko atau sumber">{(id) => <input id={id} className={input} value={source} onChange={(e) => setSource(e.target.value)} />}</Field>
        {error && <Notice>{error}</Notice>}
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>Batal</Button>
          <Button kind="main" type="submit" disabled={!ready || busy}>Simpan harga</Button>
        </div>
      </form>
    </Dialog>
  );
}
