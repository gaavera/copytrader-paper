"use client";

import {
  Area,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { number } from "@/lib/format";

export interface ChartSeries {
  key: string;
  name: string;
  /** `measured`: línea continua. `estimated`: discontinua. `band`: franja de incertidumbre. */
  kind?: "measured" | "estimated" | "band";
  color?: string;
  bandKeys?: [string, string];
  axis?: "left" | "right";
}

const COLOURS = ["#386b52", "#7a837d", "#9a6b16", "#4a6b86"];
const AXIS = { stroke: "#cfd6d0", fontSize: 11, tickLine: false };

export function Chart({
  data,
  series,
  xKey = "x",
  unit,
  rightUnit,
  height = 220,
  reference,
}: {
  data: Record<string, number | string | null>[];
  series: ChartSeries[];
  xKey?: string;
  unit?: string;
  rightUnit?: string;
  height?: number;
  reference?: [number, number] | null;
}) {
  const hasRight = series.some((s) => s.axis === "right");
  return (
    <div style={{ height }} className="w-full">
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={data} margin={{ top: 8, right: hasRight ? 8 : 16, bottom: 0, left: -12 }}>
          <CartesianGrid stroke="#e4e8e4" vertical={false} />
          <XAxis dataKey={xKey} {...AXIS} axisLine={{ stroke: "#e4e8e4" }} minTickGap={28} />
          <YAxis
            yAxisId="left"
            {...AXIS}
            axisLine={false}
            width={54}
            tickFormatter={(value: number) => number(value, Math.abs(value) < 10 ? 1 : 0)}
            label={
              unit
                ? { value: unit, position: "insideTopLeft", fontSize: 11, fill: "#7a837d", dy: -16, dx: 14 }
                : undefined
            }
          />
          {hasRight ? (
            <YAxis
              yAxisId="right"
              orientation="right"
              {...AXIS}
              axisLine={false}
              width={46}
              tickFormatter={(value: number) => number(value, 1)}
              label={
                rightUnit
                  ? { value: rightUnit, position: "insideTopRight", fontSize: 11, fill: "#7a837d", dy: -16 }
                  : undefined
              }
            />
          ) : null}
          <Tooltip
            contentStyle={{
              border: "1px solid #e4e8e4",
              borderRadius: 4,
              fontSize: 12,
              fontVariantNumeric: "tabular-nums",
              boxShadow: "none",
            }}
            labelStyle={{ color: "#7a837d", fontSize: 11 }}
            formatter={(value: number | string, name: string) => [
              `${typeof value === "number" ? number(value, 2) : value}${unit ? ` ${unit}` : ""}`,
              name,
            ]}
          />
          {series.length > 1 ? (
            <Legend iconType="plainline" wrapperStyle={{ fontSize: 11, paddingTop: 6 }} />
          ) : null}
          {reference ? (
            <Area
              yAxisId="left"
              dataKey={() => reference[1]}
              baseValue={reference[0]}
              fill="#e7efe9"
              stroke="none"
              isAnimationActive={false}
              legendType="none"
              tooltipType="none"
            />
          ) : null}
          {series.map((item, index) =>
            item.kind === "band" && item.bandKeys ? (
              <Area
                key={item.key}
                yAxisId={item.axis ?? "left"}
                dataKey={item.bandKeys[1]}
                baseValue="dataMin"
                fill={item.color ?? COLOURS[index % COLOURS.length]}
                fillOpacity={0.12}
                stroke="none"
                name={item.name}
                isAnimationActive={false}
              />
            ) : (
              <Line
                key={item.key}
                yAxisId={item.axis ?? "left"}
                type="monotone"
                dataKey={item.key}
                name={item.name}
                stroke={item.color ?? COLOURS[index % COLOURS.length]}
                strokeWidth={1.4}
                strokeDasharray={item.kind === "estimated" ? "4 3" : undefined}
                dot={false}
                connectNulls={false}
                isAnimationActive={false}
              />
            ),
          )}
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}
