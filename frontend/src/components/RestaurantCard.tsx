import { Clock, MapPin, Star } from 'lucide-react'
import type { Restaurant } from '../types/api'

interface RestaurantCardProps {
  restaurant: Restaurant
  onViewMenu: (restaurant: Restaurant) => void
}

export function RestaurantCard({ restaurant, onViewMenu }: RestaurantCardProps) {
  return (
    <div className="bg-white border border-stone-200 rounded-2xl p-4 shadow-sm hover:shadow-md transition flex flex-col justify-between gap-3">
      <div>
        <div className="flex items-start justify-between gap-2">
          <div>
            <h4 className="font-semibold text-sm text-stone-900">{restaurant.name}</h4>
            <p className="text-xs text-stone-500 mt-0.5">{restaurant.cuisine}</p>
          </div>
          <span
            className={`px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase ${
              restaurant.is_open
                ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                : 'bg-stone-100 text-stone-500 border border-stone-200'
            }`}
          >
            {restaurant.is_open ? 'Open' : 'Closed'}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-3 mt-3 text-xs text-stone-600">
          <span className="inline-flex items-center gap-1 font-medium text-stone-800">
            <Star className="w-3.5 h-3.5 fill-amber-400 text-amber-400" />
            {restaurant.rating}
          </span>
          <span className="inline-flex items-center gap-1">
            <Clock className="w-3.5 h-3.5 text-stone-400" />
            {restaurant.estimated_delivery_minutes} min
          </span>
          <span className="inline-flex items-center gap-1">
            <MapPin className="w-3.5 h-3.5 text-stone-400" />
            {restaurant.city}
          </span>
          <span className="text-stone-500">{'₹'.repeat(restaurant.price_band)}</span>
        </div>
      </div>

      <button
        type="button"
        onClick={() => onViewMenu(restaurant)}
        className="w-full rounded-xl border border-stone-200 bg-stone-50 hover:bg-[#fff1eb] hover:border-[#e85d2a]/40 hover:text-[#c94a1d] text-xs font-semibold py-2 transition"
      >
        View Menu
      </button>
    </div>
  )
}
