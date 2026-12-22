"use client";
import { useEffect, useId, useRef, useState } from "react";
import type { Status, VersionStatus } from "@/lib/api";

export const input = "w-full rounded border border-line bg-white px-2 py-1.5 disabled:bg-bench disabled:text-mute";

export function Button({ kind = "plain", ...p }: React.ButtonHTMLAttributes<HTMLButtonElement> & { kind?: "main" | "plain" | "quiet" }) {
  const look = {
    main: "bg-ink text-white hover:bg-ink/85",
    plain: "border border-line bg-white hover:border-mute",
    quiet: "text-mute underline-offset-2 hover:text-ink hover:underline",
  }[kind];
  return <button type="button" {...p}
    className={`rounded px-3 py-1.5 font-medium whitespace-nowrap disabled:cursor-not-allowed disabled:opacity-45 ${look} ${p.className ?? ""}`} />;
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: (id: string) => React.ReactNode }) {
  const id = useId();
  return (
    <div>
      <label htmlFor={id} className="mb-1 block text-mute">{label}</label>
      {children(id)}
      {hint && <p className="mt-1 text-xs text-mute">{hint}</p>}
    </div>
  );
}

/** Menerima koma atau titik desimal. Nilai yang belum sah tetap terlihat dan tidak diteruskan. */
export function Num({ label, unit, value, onChange, hint, optional, disabled, min = 0, integer }: {
  label: string; unit?: string; value: number | null; onChange: (v: number | null) => void; hint?: string;
  optional?: boolean; disabled?: boolean; min?: number; integer?: boolean;
}) {
  const show = (v: number | null) => (v === null ? "" : String(v).replace(".", ","));
  const [text, setText] = useState(show(value));
  const sent = useRef(value);
  useEffect(() => {
    if (value !== sent.current) { sent.current = value; setText(show(value)); }
  }, [value]);
  const parse = (t: string): number | null | undefined => {
    if (t.trim() === "") return optional ? null : undefined;
    const v = Number(t.trim().replace(",", "."));
    return Number.isFinite(v) && v >= min && (!integer || Number.isInteger(v)) ? v : undefined;
  };
  const bad = parse(text) === undefined;
  return (
    <Field label={label} hint={bad ? (integer ? `Isi bilangan bulat, minimal ${min}` : `Isi angka, minimal ${min}`) : hint}>
      {(id) => (
        <div className="relative">
          <input id={id} inputMode="decimal" value={text} disabled={disabled} aria-invalid={bad}
            className={`${input} ${unit ? "pr-12" : ""} ${bad ? "border-bad" : ""}`}
            onChange={(e) => {
              setText(e.target.value);
              const v = parse(e.target.value);
              if (v !== undefined) { sent.current = v; onChange(v); }
            }} />
          {unit && <span className="pointer-events-none absolute inset-y-0 right-2 flex items-center text-xs text-mute">{unit}</span>}
        </div>
      )}
    </Field>
  );
}

export function Pick<T extends string>({ label, value, options, onChange, disabled, hint }: {
  label: string; value: T | ""; options: readonly (readonly [T, string])[]; onChange: (v: T) => void; disabled?: boolean; hint?: string;
}) {
  return (
    <Field label={label} hint={hint}>
      {(id) => (
        <select id={id} value={value} disabled={disabled} className={input} onChange={(e) => onChange(e.target.value as T)}>
          {value === "" && <option value="">Pilih…</option>}
          {options.map(([v, t]) => <option key={v} value={v}>{t}</option>)}
        </select>
      )}
    </Field>
  );
}

export function Tick({ label, checked, onChange, disabled }: { label: React.ReactNode; checked: boolean; onChange: (v: boolean) => void; disabled?: boolean }) {
  return (
    <label className="flex items-start gap-2">
      <input type="checkbox" className="mt-0.5 size-4 accent-ink" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
      <span>{label}</span>
    </label>
  );
}

const CHECK: Record<Status, [string, string]> = {
  PASS: ["Lolos", "text-ok"], WARNING: ["Peringatan", "text-warn"], FAIL: ["Gagal", "text-bad"],
  NOT_VERIFIED: ["Belum diverifikasi", "text-warn"],
};
export const CheckStatus = ({ s }: { s: Status }) => <span className={`font-medium whitespace-nowrap ${CHECK[s][1]}`}>{CHECK[s][0]}</span>;

const VERSION: Record<VersionStatus, [string, string]> = {
  CONCEPT: ["Konsep", "text-bad"], VALIDATED: ["Lolos pemeriksaan", "text-pick"], PRODUCTION_READY: ["Siap produksi", "text-ok"],
};
export const VersionBadge = ({ s }: { s: VersionStatus }) => <span className={`font-medium ${VERSION[s][1]}`}>{VERSION[s][0]}</span>;

export const Notice = ({ children }: { children: React.ReactNode }) =>
  <p role="alert" className="rounded border border-bad/40 bg-bad/5 px-3 py-2 text-bad">{children}</p>;

export function Table({ head, children, right = [] }: { head: string[]; children: React.ReactNode; right?: number[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-left [&_td]:border-t [&_td]:border-line [&_td]:px-2 [&_td]:py-1.5 [&_th]:px-2 [&_th]:py-1.5">
        <thead><tr>{head.map((h, i) => <th key={i} className={`font-medium whitespace-nowrap text-mute ${right.includes(i) ? "text-right" : ""}`}>{h}</th>)}</tr></thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

export function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: React.ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => { ref.current?.showModal(); }, []);
  return (
    <dialog ref={ref} onClose={onClose} aria-label={title}
      className="m-auto max-h-[90dvh] w-[min(34rem,94vw)] overflow-y-auto rounded-lg p-5 text-ink backdrop:bg-ink/40">
      <h2 className="mb-4 text-lg font-semibold">{title}</h2>
      {children}
    </dialog>
  );
}

/** Menjalankan aksi async satu per satu dan menampung pesan galatnya. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true); setError("");
    try { await fn(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  return { busy, error, run };
}
