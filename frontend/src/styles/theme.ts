/* 主题：原型 CSS 变量 → AntD Token（ARCHITECTURE 12.2） */
import type { ThemeConfig } from 'antd'
import { theme as antdTheme } from 'antd'

export const colors = {
  brand: '#0B7285',
  brandInk: '#075863',
  bg: '#F4F6F9',
  surface: '#FFFFFF',
  surface2: '#F7F9FC',
  line: '#E2E8F0',
  text: '#0B1220',
  text2: '#41506B',
  text3: '#667085',
  ok: '#0F7B52',
  okSoft: '#E6F6EE',
  warn: '#A85A05',
  warnSoft: '#FFF4E3',
  crit: '#B32248',
  critSoft: '#FDEBEF',
  off: '#5A6B84',
  offSoft: '#F2F4F7',
  // 图表指标色
  mTemp: '#C2410C',
  mAmp: '#0E7490',
  mVib: '#6D28D9',
  mLoad: '#1D4ED8',
}

export const statusMeta: Record<string, { label: string; color: string; bg: string }> = {
  ok: { label: '正常', color: colors.ok, bg: colors.okSoft },
  warn: { label: '预警', color: colors.warn, bg: colors.warnSoft },
  crit: { label: '告警', color: colors.crit, bg: colors.critSoft },
  off: { label: '离线', color: colors.off, bg: colors.offSoft },
}

export const levelMeta: Record<string, { label: string; color: string; bg: string }> = {
  crit: { label: '严重', color: colors.crit, bg: colors.critSoft },
  warn: { label: '预警', color: colors.warn, bg: colors.warnSoft },
  info: { label: '提示', color: colors.brand, bg: '#E6F4F6' },
}

export const operatingMeta: Record<string, string> = {
  running: '运行',
  standby: '待机',
  off: '关机',
}

export const lightTheme: ThemeConfig = {
  algorithm: antdTheme.defaultAlgorithm,
  token: {
    colorPrimary: colors.brand,
    colorBgLayout: colors.bg,
    colorBgContainer: colors.surface,
    colorText: colors.text,
    colorTextSecondary: colors.text2,
    colorTextTertiary: colors.text3,
    colorBorderSecondary: colors.line,
    colorBorder: '#CBD5E1',
    colorSuccess: colors.ok,
    colorWarning: colors.warn,
    colorError: colors.crit,
    borderRadiusLG: 12,
    borderRadius: 8,
    fontSize: 13,
    fontFamily:
      "'PingFang SC','Hiragino Sans GB','Microsoft YaHei','Noto Sans SC',system-ui,-apple-system,'Segoe UI',sans-serif",
  },
  components: {
    Layout: { siderBg: colors.surface, headerBg: colors.surface, bodyBg: colors.bg },
    Menu: { itemBg: colors.surface, itemSelectedBg: '#E6F4F6', itemSelectedColor: colors.brandInk, itemHeight: 38 },
    Table: { headerBg: colors.surface2, rowHoverBg: '#F4F7FB', cellPaddingBlock: 10 },
    Card: { paddingLG: 16 },
  },
}

export const compactTheme: ThemeConfig = {
  ...lightTheme,
  algorithm: antdTheme.compactAlgorithm,
  token: { ...lightTheme.token, fontSize: 12.5 },
}
