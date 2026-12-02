/**
 * chartKit: the one place a Plotly wrapper gets its look.
 *
 * Transparent paper, JetBrains Mono, grid from the chart tokens, legend as chips
 * above the plot, solid panel around it. Wrappers pass only what is specific to
 * the chart (axis titles, margins); everything else lives here.
 */

import type { ReactNode } from 'react';
import { Box, Typography } from '@mui/material';
import { color, FONT_MONO, radius } from '../../theme/tokens';

/* ---------------------------------------------------------------- */
/*  Plotly layout / config                                           */
/* ---------------------------------------------------------------- */

export const plotFont = { family: FONT_MONO, size: 11, color: color.chart.axis };

export function plotAxis(over: Partial<Plotly.LayoutAxis> = {}): Partial<Plotly.LayoutAxis> {
  return {
    gridcolor: color.chart.grid,
    zerolinecolor: color.chart.axisLine,
    linecolor: color.chart.axisLine,
    color: color.chart.axis,
    tickfont: { size: 10 },
    ...over,
  };
}

export function plotLayout(over: Partial<Plotly.Layout> = {}): Partial<Plotly.Layout> {
  return {
    paper_bgcolor: color.chart.paper,
    plot_bgcolor: color.chart.plot,
    font: plotFont,
    dragmode: 'pan',
    showlegend: false,
    hovermode: 'closest',
    hoverlabel: {
      bgcolor: color.chart.tooltipBg,
      bordercolor: color.chart.tooltipBorder,
      font: { family: FONT_MONO, size: 11, color: color.text.primary },
    },
    margin: { l: 60, r: 24, t: 16, b: 50 },
    ...over,
  };
}

export function plotConfig(
  filename?: string,
  width = 1200,
  height = 800,
): Partial<Plotly.Config> {
  return {
    displayModeBar: 'hover',
    displaylogo: false,
    scrollZoom: false,
    modeBarButtonsToRemove: ['zoom2d', 'lasso2d', 'select2d'] as any,
    ...(filename
      ? { toImageButtonOptions: { format: 'png', filename, width, height, scale: 2 } }
      : {}),
    responsive: true,
  };
}

/* ---------------------------------------------------------------- */
/*  Panel pieces                                                     */
/* ---------------------------------------------------------------- */

export interface LegendItem {
  label: string;
  color: string;
}

/** Legend as chips above the plot. Static: the plot owns hover. */
export function LegendChips({ items }: { items: LegendItem[] }) {
  return (
    <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1, mb: 1.5 }}>
      {items.map((it) => (
        <Box
          key={it.label}
          sx={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: 0.75,
            px: 1,
            py: 0.25,
            bgcolor: color.bg.raised,
            borderRadius: `${radius.sm}px`,
          }}
        >
          <Box sx={{ width: 8, height: 8, bgcolor: it.color, flexShrink: 0 }} />
          <Typography variant="caption" sx={{ color: 'text.secondary' }}>
            {it.label}
          </Typography>
        </Box>
      ))}
    </Box>
  );
}

/** Solid resting panel around a chart. A caption says how to read it. */
export function ChartPanel({
  title,
  caption,
  legend,
  children,
}: {
  title?: string;
  caption?: ReactNode;
  legend?: LegendItem[];
  children: ReactNode;
}) {
  return (
    <Box
      sx={{
        border: `1px solid ${color.border.subtle}`,
        borderRadius: `${radius.md}px`,
        bgcolor: color.bg.surface,
        overflow: 'hidden',
      }}
    >
      <Box sx={{ p: 2.5 }}>
        {title && (
          <Typography variant="h6" sx={{ color: 'text.primary', mb: 0.5 }}>
            {title}
          </Typography>
        )}
        {caption && (
          <Typography variant="caption" sx={{ display: 'block', color: color.text.muted, mb: 1.5 }}>
            {caption}
          </Typography>
        )}
        {legend && legend.length > 0 && <LegendChips items={legend} />}
        {children}
      </Box>
    </Box>
  );
}

/** Empty state: says what is missing and what to do next. */
export function ChartEmpty({ title, children }: { title?: string; children: ReactNode }) {
  return (
    <Box
      sx={{
        border: `1px solid ${color.border.subtle}`,
        borderRadius: `${radius.md}px`,
        bgcolor: color.bg.surface,
        p: 2.5,
      }}
    >
      {title && (
        <Typography variant="h6" sx={{ color: 'text.primary', mb: 0.5 }}>
          {title}
        </Typography>
      )}
      <Typography variant="body2" sx={{ color: color.text.muted }}>
        {children}
      </Typography>
    </Box>
  );
}

/** One number: label, value, optional sub-line. Raised tile, value coloured by role. */
export function StatTile({
  label,
  value,
  sub,
  valueColor = color.text.primary,
}: {
  label: string;
  value: ReactNode;
  sub?: ReactNode;
  valueColor?: string;
}) {
  return (
    <Box
      sx={{
        minWidth: 140,
        flex: 1,
        p: 1.5,
        bgcolor: color.bg.raised,
        borderRadius: `${radius.sm}px`,
      }}
    >
      <Typography variant="metricMD" sx={{ color: valueColor }}>
        {value}
      </Typography>
      <Typography variant="label" sx={{ display: 'block', color: color.text.muted, mt: 0.5 }}>
        {label}
      </Typography>
      {sub && (
        <Typography variant="caption" sx={{ display: 'block', color: color.text.muted }}>
          {sub}
        </Typography>
      )}
    </Box>
  );
}
