// One fixed color per category, so a category is the same color in the chart, the table and
// the chips. The six hues are a validated pastel set (lightness band, chroma and color-blind
// separation checked with the dataviz validator); "Other" is a neutral gray.
export const CATEGORY_COLORS: Record<string, string> = {
  'How-to': '#a78bda',
  Frustration: '#ec9158',
  'Feature request': '#4fbf9f',
  Complaint: '#d8a43a',
  Broken: '#e58aae',
  Cost: '#77b866',
  Other: '#a9b1bf',
}

export const categoryColor = (category: string) => CATEGORY_COLORS[category] ?? CATEGORY_COLORS.Other

// The single-series trend line uses a slightly deeper step of the accent red so a 2px line
// clears 3:1 contrast on white.
export const TREND_COLOR = '#e0707c'
