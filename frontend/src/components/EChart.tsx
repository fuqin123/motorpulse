/* ECharts 按需引入 + 尺寸自适应封装 */
import { useEffect, useRef } from 'react'
import * as echarts from 'echarts/core'
import {
  BarChart, HeatmapChart, LineChart, PieChart, ScatterChart, CustomChart,
} from 'echarts/charts'
import {
  DataZoomComponent, GridComponent, LegendComponent, MarkLineComponent, TooltipComponent, VisualMapComponent,
} from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'

echarts.use([
  LineChart, ScatterChart, PieChart, BarChart, HeatmapChart, CustomChart,
  GridComponent, TooltipComponent, LegendComponent, MarkLineComponent, DataZoomComponent, VisualMapComponent,
  CanvasRenderer,
])

export { echarts }

export interface EChartProps {
  option: echarts.EChartsCoreOption
  height?: number | string
  onClick?: (params: { name?: string; componentType?: string; data?: unknown; value?: unknown }) => void
}

export function EChart({ option, height = 260, onClick }: EChartProps) {
  const ref = useRef<HTMLDivElement>(null)
  const chartRef = useRef<echarts.ECharts | null>(null)
  const onClickRef = useRef(onClick)
  onClickRef.current = onClick

  useEffect(() => {
    if (!ref.current) return
    const chart = echarts.init(ref.current)
    chartRef.current = chart
    const ro = new ResizeObserver(() => chart.resize())
    ro.observe(ref.current)
    chart.on('click', (p: { name?: string; componentType?: string; data?: unknown; value?: unknown }) => onClickRef.current?.(p))
    return () => {
      ro.disconnect()
      chart.dispose()
    }
  }, [])

  useEffect(() => {
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    chartRef.current?.setOption(
      { animationDuration: reduced ? 0 : 300, ...option },
      { notMerge: true },
    )
  }, [option])

  return <div ref={ref} style={{ width: '100%', height }} />
}
