import { categoryColor } from '../lib/categories'

// The color is a small swatch beside the name; the name itself stays in the text color.
export function CategoryChip({ category }: { category: string }) {
  return (
    <span className="chip">
      <span className="swatch" style={{ background: categoryColor(category) }} />
      {category}
    </span>
  )
}
