import { Clock, Minus, Plus, ShoppingBag, Trash2 } from 'lucide-react'
import type { Cart } from '../types/api'

interface CartPanelProps {
  cart: Cart | null
  busy: boolean
  onUpdateQty: (dishId: string, quantity: number) => void
  onRemove: (dishId: string) => void
  onPreviewOrder: () => void
}

export function CartPanel({
  cart,
  busy,
  onUpdateQty,
  onRemove,
  onPreviewOrder,
}: CartPanelProps) {
  const items = cart?.items ?? []

  if (!items.length) {
    return (
      <div className="flex flex-col items-center justify-center text-center py-12 px-4">
        <div className="w-12 h-12 rounded-2xl bg-stone-100 flex items-center justify-center mb-3">
          <ShoppingBag className="w-5 h-5 text-stone-400" />
        </div>
        <p className="text-sm font-semibold text-stone-700">Your cart is empty</p>
        <p className="text-xs text-stone-500 mt-1 max-w-[220px]">
          Ask Genie to search restaurants or click Add on any safe dish to start building your meal.
        </p>
      </div>
    )
  }

  return (
    <div className="flex flex-col h-full">
      {cart?.restaurant_name && (
        <div className="pb-3 mb-3 border-b border-stone-200">
          <p className="text-xs font-semibold text-stone-900">{cart.restaurant_name}</p>
          {cart.estimated_minutes && (
            <p className="text-[11px] text-stone-500 inline-flex items-center gap-1 mt-0.5">
              <Clock className="w-3 h-3" />
              Estimated delivery: {cart.estimated_minutes} min
            </p>
          )}
        </div>
      )}

      <div className="space-y-3 flex-1 overflow-y-auto scrollbar-thin pr-1">
        {items.map((item) => (
          <div key={item.dish_id} className="bg-stone-50 border border-stone-200 rounded-xl p-3">
            <div className="flex items-start justify-between gap-2">
              <div>
                <p className="text-xs font-semibold text-stone-900">{item.dish_name}</p>
                <p className="text-[11px] text-stone-500 mt-0.5">₹{item.unit_price} each</p>
              </div>
              <button
                type="button"
                disabled={busy}
                onClick={() => onRemove(item.dish_id)}
                className="text-stone-400 hover:text-red-600 transition p-1"
                aria-label={`Remove ${item.dish_name}`}
              >
                <Trash2 className="w-3.5 h-3.5" />
              </button>
            </div>
            <div className="flex items-center justify-between mt-2.5">
              <div className="inline-flex items-center border border-stone-300 bg-white rounded-lg overflow-hidden">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() =>
                    item.quantity <= 1
                      ? onRemove(item.dish_id)
                      : onUpdateQty(item.dish_id, item.quantity - 1)
                  }
                  className="px-2 py-1 hover:bg-stone-100 disabled:opacity-40"
                >
                  <Minus className="w-3 h-3" />
                </button>
                <span className="px-2.5 text-xs font-semibold">{item.quantity}</span>
                <button
                  type="button"
                  disabled={busy || item.quantity >= 50}
                  onClick={() => onUpdateQty(item.dish_id, item.quantity + 1)}
                  className="px-2 py-1 hover:bg-stone-100 disabled:opacity-40"
                >
                  <Plus className="w-3 h-3" />
                </button>
              </div>
              <span className="text-xs font-bold text-stone-900">₹{item.line_total}</span>
            </div>
          </div>
        ))}
      </div>

      <div className="pt-4 mt-4 border-t border-stone-200 space-y-2 text-xs">
        <div className="flex justify-between text-stone-600">
          <span>Subtotal</span>
          <span>₹{cart?.subtotal_amount ?? 0}</span>
        </div>
        <div className="flex justify-between text-stone-600">
          <span>Delivery fee</span>
          <span>{cart?.delivery_fee === 0 ? 'FREE' : `₹${cart?.delivery_fee ?? 0}`}</span>
        </div>
        {(cart?.subtotal_amount ?? 0) > 0 && (cart?.subtotal_amount ?? 0) <= 500 && (
          <p className="text-[11px] text-emerald-700">
            Add ₹{501 - (cart?.subtotal_amount ?? 0)} more for free delivery.
          </p>
        )}
        <div className="flex justify-between text-sm font-bold text-stone-900 pt-2 border-t border-stone-100">
          <span>Total</span>
          <span>₹{cart?.total_amount ?? 0}</span>
        </div>

        <button
          type="button"
          disabled={busy || cart?.restaurant_is_open === false}
          onClick={onPreviewOrder}
          className="w-full mt-2 rounded-xl bg-stone-900 hover:bg-stone-800 disabled:opacity-50 text-white text-xs font-semibold py-2.5 transition"
        >
          Preview Order & Confirm
        </button>
      </div>
    </div>
  )
}
