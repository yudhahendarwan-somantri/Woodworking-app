"use client";
import type { CuttingJob, Sheet, Version } from "@/lib/api";
import { mm } from "@/lib/design";
import { Table } from "./ui";

const QUALITY = {
  OPTIMAL: "Jumlah ini terbukti minimum", BEST_FOUND: "Terbaik yang ditemukan, minimum belum terbukti",
  FEASIBLE: "Layak, dari satu strategi",
};

export default function Cutting({ v }: { v: Version }) {
  const name = (key: string) => Object.values(v.materials).find((m) => m.key === key)?.name ?? key;
  return (
    <div className="space-y-8">
      {v.cutting.map((j) => (
        <section key={j.id}>
          <h2 className="text-base font-semibold">{name(j.material_key)}: {j.patterns.length} {j.form === "sheet" ? "lembar" : "batang"}</h2>
          <p className="mb-3 text-mute">
            {QUALITY[j.quality]}. Kerf {mm(j.kerf)} mm.
            {j.utilization !== null && ` Komponen mengisi ${mm(j.utilization)}% area pakai; ${mm(j.scrap_percent!)}% dari lembar utuh benar-benar terbuang.`}
          </p>
          {j.form === "sheet" ? <Sheets j={j} v={v} /> : <Bars j={j} />}
        </section>
      ))}
      <section>
        <h2 className="mb-2 text-base font-semibold">Cutting list</h2>
        <Table head={["Kode", "Komponen", "Jumlah", "Material", "Potong P × L (mm)", "Tebal", "Serat"]}>
          {v.components.map((c) => (
            <tr key={c.code}>
              <td className="font-medium">{c.code}</td><td>{c.name}</td><td>{c.quantity}</td><td>{name(c.material_key!)}</td>
              <td className="whitespace-nowrap">{mm(c.cut_length)} × {mm(c.cut_width)}</td><td>{mm(c.thickness)}</td>
              <td>{c.grain_locked ? "ikut panjang" : "bebas"}</td>
            </tr>
          ))}
        </Table>
      </section>
    </div>
  );
}

function Sheets({ j, v }: { j: CuttingJob; v: Version }) {
  const m = Object.values(v.materials).find((x) => x.key === j.material_key)!;
  return (
    <div className="grid gap-4 xl:grid-cols-2">
      {j.patterns.map((p) => (
        <figure key={p.id} className="rounded-lg border border-line bg-white p-3">
          <figcaption className="mb-2 font-medium">Lembar {p.sheet_no}</figcaption>
          <SheetDrawing sheet={p} length={m.stock_length} width={m.stock_width} />
        </figure>
      ))}
    </div>
  );
}

export function SheetDrawing({ sheet: p, length: L, width: W }: { sheet: Sheet; length: number; width: number }) {
  return (
    <>
      {/* Titik nol di kiri bawah, sama dengan PDF. */}
      <svg viewBox={`-4 -4 ${L + 8} ${W + 8}`} role="img" aria-label={`Pola potong lembar ${p.sheet_no}`} className="w-full">
        <rect width={L} height={W} fill="var(--color-bench)" stroke="var(--color-ink)" strokeWidth="4" />
        {p.offcuts.map(([x, y, w, h], i) => (
          <Piece key={i} x={x!} y={W - y! - h!} w={w!} h={h!} fill="var(--color-offcut)" lines={["Sisa", `${mm(w!)} × ${mm(h!)}`]} dashed />
        ))}
        {p.placements.map((q, i) => (
          <Piece key={i} x={q.x} y={W - q.y - q.width} w={q.length} h={q.width} fill="var(--color-wood)" lines={[q.code, `${mm(q.length)} × ${mm(q.width)}`]} />
        ))}
      </svg>
      <details className="mt-2">
        <summary className="cursor-pointer text-mute">Urutan potong ({p.cuts.length} potongan)</summary>
        <ol className="mt-2 columns-1 gap-6 pl-6 text-mute [list-style:decimal] sm:columns-2">
          {p.cuts.map((c, i) => (
            <li key={i}>{c.axis === "x" ? "Melintang di X" : "Memanjang di Y"} <span className="text-ink">{mm(c.position)}</span>, dari {mm(c.start)} sampai {mm(c.end)}</li>
          ))}
        </ol>
        <p className="mt-2 text-xs text-mute">X dari kiri, Y dari bawah. Mata gergaji di sisi luar garis, menjauhi sudut nol.</p>
      </details>
    </>
  );
}

function Piece({ x, y, w, h, fill, lines, dashed }: { x: number; y: number; w: number; h: number; fill: string; lines: string[]; dashed?: boolean }) {
  const upright = h > w && w < 330;
  const across = upright ? w : h, along = upright ? h : w;
  const size = Math.min(44, across * 0.7, (along - 8) / (Math.max(...lines.map((l) => l.length)) * 0.58));
  const both = across > size * 2.5;
  return (
    <g>
      <rect x={x} y={y} width={w} height={h} fill={fill} stroke="var(--color-woodline)" strokeWidth="3" strokeDasharray={dashed ? "14 10" : undefined} />
      <text transform={`translate(${x + w / 2} ${y + h / 2}) ${upright ? "rotate(-90)" : ""}`} textAnchor="middle" fontSize={size} fill="var(--color-ink)">
        {both
          ? <><tspan x="0" dy="-0.2em" fontWeight="600">{lines[0]}</tspan><tspan x="0" dy="1.15em">{lines[1]}</tspan></>
          : <tspan x="0" dy="0.35em" fontWeight="600">{lines[0]}</tspan>}
      </text>
    </g>
  );
}

function Bars({ j }: { j: CuttingJob }) {
  return (
    <Table head={["Batang", "Potongan", "Sisa (mm)"]}>
      {j.patterns.map((p) => (
        <tr key={p.id}>
          <td>{p.sheet_no}</td>
          <td>{p.placements.map((q) => `${q.code} ${mm(q.length)}`).join(", ")}</td>
          <td>{mm(p.offcuts[0]?.[2] ?? 0)}</td>
        </tr>
      ))}
    </Table>
  );
}
