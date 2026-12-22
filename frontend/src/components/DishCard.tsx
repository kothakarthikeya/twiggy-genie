import { Clock, Flame, Plus, Star, Utensils } from 'lucide-react'
import type { Dish } from '../types/api'

interface DishCardProps {
  dish: Dish
  onAdd: (dish: Dish) => void
  disabled?: boolean
}

const VEG_STYLE: Record<Dish['veg_type'], { dot: string; border: string; label: string; bg: string }> = {
  veg: {
    dot: 'bg-[#1e8e5a]',
    border: 'border-[#1e8e5a]',
    label: 'Veg',
    bg: 'from-emerald-50 to-teal-50 text-emerald-700',
  },
  egg: {
    dot: 'bg-amber-500',
    border: 'border-amber-500',
    label: 'Egg',
    bg: 'from-amber-50 to-orange-50 text-amber-700',
  },
  nonveg: {
    dot: 'bg-red-600',
    border: 'border-red-600',
    label: 'Non-Veg',
    bg: 'from-rose-50 to-orange-50 text-rose-700',
  },
}

export function DishCard({ dish, onAdd, disabled }: DishCardProps) {
  const style = VEG_STYLE[dish.veg_type]

  return (
    <div className="bg-white border border-stone-200 rounded-2xl overflow-hidden shadow-sm hover:shadow-md transition flex flex-col">
      {/* Clean category visual banner (no broken external image URLs). */}
      <div className={`h-20 bg-gradient-to-br ${style.bg} px-3.5 py-2.5 flex items-start justify-between`}>
        <div className="flex items-center gap-1.5">
          <span className={`w-4 h-4 rounded-sm border-2 ${style.border} bg-white flex items-center justify-center`}>
            <span className={`w-2 h-2 rounded-full ${style.dot}`} />
          </span>
          {dish.jain_friendly && (
            <span className="px-1.5 py-0.5 rounded bg-white/80 text-[10px] font-semibold text-emerald-800">
              Jain
            </span>
          )}
        </div>
        <Utensils className="w-7 h-7 opacity-25 self-end" />
      </div>

      <div className="p-3.5 flex-1 flex flex-col justify-between gap-2.5">
        <div>
          <h4 className="text-sm font-semibold text-stone-900 leading-snug">{dish.name}</h4>
          <div className="flex items-center gap-2.5 mt-1.5 text-[11px] text-stone-500">
            <span className="inline-flex items-center gap-0.5 text-stone-700 font-medium">
              <Star className="w-3 h-3 fill-amber-400 text-amber-400" />
              {dish.rating}
            </span>
            <span className="inline-flex items-center gap-0.5">
              <Clock className="w-3 h-3" />
              {dish.prep_minutes}m
            </span>
            {dish.spice_level > 0 && (
              <span className="inline-flex items-center gap-0.5 text-orange-600">
                <Flame className="w-3 h-3" />
                {dish.spice_level}/5
              </span>
            )}
          </div>

          {dish.allergens.length > 0 && (
            <div className="mt-2 flex flex-wrap gap-1">
              {dish.allergens.map((a) => (
                <span
                  key={a}
                  className="px-1.5 py-0.5 rounded bg-amber-50 border border-amber-200 text-[10px] font-medium text-amber-800"
                >
                  {a.replace('_', ' ')}
                </span>
              ))}
            </div>
          )}
        </div>

        <div className="flex items-center justify-between pt-2 border-t border-stone-100">
          <span className="text-sm font-bold text-stone-900">₹{dish.price}</span>
          <button
            type="button"
            disabled={disabled}
            onClick={() => onAdd(dish)}
            className="inline-flex items-center gap-1 rounded-lg bg-[#e85d2a] hover:bg-[#c94a1d] disabled:opacity-40 text-white text-xs font-semibold px-3 py-1.5 transition"
          >
            <Plus className="w-3.5 h-3.5" />
            Add
          </button>
        </div>
      </div>
    </div>
  )
}
