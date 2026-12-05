import { Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { money0 } from "../lib/api";

export const C = { primary: "#1D4ED8", muted: "#A7B4CC", red: "#B91C1C", amber: "#D97706", green: "#15803D", ai: "#6D28D9", grid: "#EEF1F5" };
export const SEV_COLOR: Record<string, string> = { high: C.red, medium: C.amber, low: C.muted };

const tip = { contentStyle: { borderRadius: 6, border: "1px solid #E3E7EE", fontSize: 12, boxShadow: "0 4px 12px rgba(15,27,51,.08)" }, cursor: { fill: "rgba(29,78,216,.06)" } };
const kfmt = (v: number) => (Math.abs(v) >= 1000 ? `$${(v / 1000).toFixed(v >= 10000 ? 0 : 1)}k` : `$${v}`);

export function HBar({ data, x, y, height = 220, color = C.primary, format = money0, colors, yWidth = 150 }: { data: any[]; x: string; y: string; height?: number; color?: string; format?: (n: number) => string; colors?: (d: any) => string; yWidth?: number }) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} layout="vertical" margin={{ left: 8, right: 24, top: 4, bottom: 4 }}>
        <CartesianGrid horizontal={false} stroke={C.grid} />
        <XAxis type="number" tickFormatter={format === money0 ? kfmt : undefined} axisLine={false} tickLine={false} allowDecimals={false} />
        <YAxis type="category" dataKey={y} width={yWidth} axisLine={false} tickLine={false} tick={{ fontSize: 11 }} />
        <Tooltip {...tip} formatter={(v: any) => format(v)} />
        <Bar dataKey={x} radius={[0, 3, 3, 0]} maxBarSize={18} fill={color}>
          {colors && data.map((d, i) => <Cell key={i} fill={colors(d)} />)}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

export function VBar({ data, x, series, height = 240, format = money0, stacked }: { data: any[]; x: string; series: { key: string; name: string; color: string }[]; height?: number; format?: (n: number) => string; stacked?: boolean }) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} margin={{ left: 0, right: 8, top: 8, bottom: 4 }}>
        <CartesianGrid vertical={false} stroke={C.grid} />
        <XAxis dataKey={x} axisLine={false} tickLine={false} interval={0} tick={{ fontSize: 11 }} />
        <YAxis tickFormatter={format === money0 ? kfmt : undefined} axisLine={false} tickLine={false} width={48} allowDecimals={false} />
        <Tooltip {...tip} formatter={(v: any) => format(v)} />
        {series.length > 1 && <Legend iconType="square" iconSize={10} />}
        {series.map((s) => <Bar key={s.key} dataKey={s.key} name={s.name} fill={s.color} radius={stacked ? 0 : [3, 3, 0, 0]} maxBarSize={28} stackId={stacked ? "a" : undefined} />)}
      </BarChart>
    </ResponsiveContainer>
  );
}

export function TrendLine({ data, x, y, height = 220, color = C.primary }: { data: any[]; x: string; y: string; height?: number; color?: string }) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={data} margin={{ left: 0, right: 12, top: 8, bottom: 4 }}>
        <CartesianGrid vertical={false} stroke={C.grid} />
        <XAxis dataKey={x} axisLine={false} tickLine={false} tick={{ fontSize: 11 }} />
        <YAxis tickFormatter={kfmt} axisLine={false} tickLine={false} width={48} />
        <Tooltip {...tip} formatter={(v: any) => money0(v)} />
        <Line type="monotone" dataKey={y} stroke={color} strokeWidth={2} dot={{ r: 2.5, fill: color }} activeDot={{ r: 4 }} />
      </LineChart>
    </ResponsiveContainer>
  );
}
