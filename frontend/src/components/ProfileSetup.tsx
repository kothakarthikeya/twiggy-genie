import { useState } from 'react'
import { ShieldCheck, Sparkles, UtensilsCrossed } from 'lucide-react'
import type { DietType, UserProfileInput } from '../types/api'

const CITIES = ['Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune']
const ALLERGEN_OPTIONS = ['peanut', 'tree_nut', 'dairy', 'gluten', 'soy', 'egg', 'shellfish']

interface ProfileSetupProps {
  onStart: (profile: UserProfileInput) => Promise<void>
  loading: boolean
  error: string | null
}

export function ProfileSetup({ onStart, loading, error }: ProfileSetupProps) {
  const [diet, setDiet] = useState<DietType>('veg')
  const [city, setCity] = useState('Bengaluru')
  const [allergens, setAllergens] = useState<string[]>([])
  const [budget, setBudget] = useState('400')
  const [address, setAddress] = useState('42 Indiranagar, Bengaluru')

  const toggleAllergen = (item: string) => {
    setAllergens((prev) =>
      prev.includes(item) ? prev.filter((a) => a !== item) : [...prev, item],
    )
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    await onStart({
      diet,
      allergens,
      city,
      budget: budget ? Number(budget) : null,
      default_address: address.trim(),
    })
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-[#faf8f5] via-white to-[#fff1eb] flex items-center justify-center p-4">
      <div className="w-full max-w-xl bg-white border border-stone-200 rounded-3xl shadow-xl shadow-stone-200/60 overflow-hidden">
        <div className="bg-stone-900 text-white px-7 py-7">
          <div className="flex items-center gap-3 mb-3">
            <div className="w-10 h-10 rounded-2xl bg-[#e85d2a] flex items-center justify-center">
              <UtensilsCrossed className="w-5 h-5" />
            </div>
            <div>
              <h1 className="text-2xl font-bold tracking-tight">Twiggy Genie</h1>
              <p className="text-xs text-stone-300">AI-powered food ordering assistant</p>
            </div>
          </div>
          <p className="text-sm text-stone-200 leading-relaxed">
            Set your dining preferences once. Genie automatically checks every dish against your
            diet and allergens before adding anything to your cart.
          </p>
        </div>

        <form onSubmit={handleSubmit} className="p-7 space-y-5">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <label className="block">
              <span className="text-xs font-semibold uppercase tracking-wide text-stone-500">
                City
              </span>
              <select
                value={city}
                onChange={(e) => setCity(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-stone-300 bg-white px-3 py-2.5 text-sm focus:border-[#e85d2a] focus:outline-none focus:ring-2 focus:ring-[#e85d2a]/20"
              >
                {CITIES.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </label>

            <label className="block">
              <span className="text-xs font-semibold uppercase tracking-wide text-stone-500">
                Diet Preference
              </span>
              <select
                value={diet}
                onChange={(e) => setDiet(e.target.value as DietType)}
                className="mt-1.5 w-full rounded-xl border border-stone-300 bg-white px-3 py-2.5 text-sm focus:border-[#e85d2a] focus:outline-none focus:ring-2 focus:ring-[#e85d2a]/20"
              >
                <option value="veg">Vegetarian</option>
                <option value="jain">Jain</option>
                <option value="egg">Eggetarian</option>
                <option value="nonveg">Non-Vegetarian</option>
              </select>
            </label>
          </div>

          <div>
            <span className="text-xs font-semibold uppercase tracking-wide text-stone-500">
              Allergens to Avoid
            </span>
            <div className="mt-2 flex flex-wrap gap-2">
              {ALLERGEN_OPTIONS.map((item) => {
                const active = allergens.includes(item)
                return (
                  <button
                    key={item}
                    type="button"
                    onClick={() => toggleAllergen(item)}
                    className={`px-3 py-1.5 rounded-full text-xs font-medium border transition ${
                      active
                        ? 'bg-amber-100 border-amber-400 text-amber-900'
                        : 'bg-stone-50 border-stone-200 text-stone-600 hover:border-stone-300'
                    }`}
                  >
                    {item.replace('_', ' ')}
                  </button>
                )
              })}
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <label className="block sm:col-span-2">
              <span className="text-xs font-semibold uppercase tracking-wide text-stone-500">
                Delivery Address
              </span>
              <input
                type="text"
                value={address}
                onChange={(e) => setAddress(e.target.value)}
                required
                minLength={5}
                placeholder="Street, area, city"
                className="mt-1.5 w-full rounded-xl border border-stone-300 px-3 py-2.5 text-sm focus:border-[#e85d2a] focus:outline-none focus:ring-2 focus:ring-[#e85d2a]/20"
              />
            </label>

            <label className="block">
              <span className="text-xs font-semibold uppercase tracking-wide text-stone-500">
                Budget (₹)
              </span>
              <input
                type="number"
                value={budget}
                onChange={(e) => setBudget(e.target.value)}
                min={50}
                placeholder="400"
                className="mt-1.5 w-full rounded-xl border border-stone-300 px-3 py-2.5 text-sm focus:border-[#e85d2a] focus:outline-none focus:ring-2 focus:ring-[#e85d2a]/20"
              />
            </label>
          </div>

          {error && (
            <div className="rounded-xl bg-red-50 border border-red-200 px-3.5 py-2.5 text-xs text-red-700">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="w-full inline-flex items-center justify-center gap-2 rounded-xl bg-[#e85d2a] hover:bg-[#c94a1d] disabled:opacity-60 text-white font-semibold py-3 px-4 transition shadow-sm"
          >
            <Sparkles className="w-4 h-4" />
            {loading ? 'Starting secure session...' : 'Start Ordering with Genie'}
          </button>

          <p className="flex items-center justify-center gap-1.5 text-[11px] text-stone-400">
            <ShieldCheck className="w-3.5 h-3.5" />
            Orders always require your explicit confirmation before placement.
          </p>
        </form>
      </div>
    </div>
  )
}
