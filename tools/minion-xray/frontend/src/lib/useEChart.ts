import { useEffect, useRef, type RefObject } from "react";
import { init, use } from "echarts/core";
import type { EChartsOption } from "echarts";
import { BarChart, LineChart } from "echarts/charts";
import { GridComponent, LegendComponent, TooltipComponent } from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import { isRecord } from "./guards";

use([BarChart, LineChart, GridComponent, TooltipComponent, LegendComponent, CanvasRenderer]);

type EChartsInstance = ReturnType<typeof init>;

export function extractDataIndex(params: unknown): number {
  if (Array.isArray(params)) {
    return extractDataIndex(params[0]);
  }
  if (isRecord(params) && typeof params.dataIndex === "number" && Number.isFinite(params.dataIndex)) {
    return params.dataIndex;
  }
  return -1;
}

/**
 * Mounts one ECharts instance per effect run, disposes it on cleanup and keeps it
 * sized to its container via ResizeObserver. `deps` must be a fixed-length list.
 */
export function useEChart(
  containerRef: RefObject<HTMLDivElement | null>,
  buildOption: () => EChartsOption,
  deps: readonly unknown[],
  onClick?: (dataIndex: number) => void,
): void {
  const buildRef = useRef(buildOption);
  const clickRef = useRef(onClick);
  buildRef.current = buildOption;
  clickRef.current = onClick;

  useEffect(() => {
    const element = containerRef.current;
    if (!element) {
      return;
    }
    const chart: EChartsInstance = init(element, undefined, { renderer: "canvas" });
    chart.setOption(buildRef.current());

    const handleClick = (params: unknown): void => {
      const dataIndex = extractDataIndex(params);
      if (dataIndex >= 0) {
        clickRef.current?.(dataIndex);
      }
    };
    chart.on("click", handleClick);

    const observer = new ResizeObserver(() => {
      if (!chart.isDisposed()) {
        chart.resize();
      }
    });
    observer.observe(element);

    return () => {
      observer.disconnect();
      chart.off("click", handleClick);
      chart.dispose();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
}
