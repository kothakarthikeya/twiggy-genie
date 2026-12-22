import { useState } from 'react'
import { AlertTriangle, CheckCircle2, MapPin, ShieldAlert } from 'lucide-react'
import type { OrderPreviewPayload } from '../types/api'

interface OrderPreviewCardProps {
  preview: OrderPreviewPayload
  busy: boolean
  onConfirm: (extraConfirmed: boolean) => void
  onCancel: () => void
}

export function OrderPreviewCard({
  preview,
  busy,
  onConfirm,
  onCancel,
}: OrderPreviewCardProps) {
  const [extraChecked, setExtraChecked] = useState(false)
  const { order, requires_extra_confirmation, expires_at } = preview
  const needsExtra = requires_extra_confirmation
  const expiryText = expires_at
    ? new Date(expires_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    : ''

  return (
    <div className="bg-white border-2 border-[#e85d2a]/30 rounded-2xl p-4 space-y-3 shadow-sm">
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-sm font-bold text-stone-900">Confirm Your Order</h3>
        {expiryText && (
          <span className="text-[11px] font-medium text-amber-800 bg-amber-50 border border-amber-200 px-2 py-0.5 rounded-full">
            Expires {expiryText}
          </span>
        )}
      </div>

      <div className="space-y-1.5 text-xs border-y border-stone-100 py-2.5">
        {order.items.map((item) => (
          <div key={item.id} className="flex justify-between gap-2">
            <span className="text-stone-700">
              {item.quantity} × {item.dish_name_snapshot}
            </span>
            <span className="font-medium text-stone-900">₹{item.line_total}</span>
          </div>
        ))}
      </div>

      <div className="text-xs text-stone-600 flex items-start gap-1.5">
        <MapPin className="w-3.5 h-3.5 text-stone-400 shrink-0 mt-0.5" />
        <span>{order.delivery_address}</span>
      </div>

      <div className="space-y-1 text-xs pt-2 border-t border-stone-100">
        <div className="flex justify-between text-stone-600">
          <span>Subtotal</span>
          <span>₹{order.subtotal_amount}</span>
        </div>
        <div className="flex justify-between text-stone-600">
          <span>Delivery fee</span>
          <span>{order.delivery_fee === 0 ? 'FREE' : `₹${order.delivery_fee}`}</span>
        </div>
        <div className="flex justify-between text-sm font-bold text-stone-900 pt-1">
          <span>Total to Pay</span>
          <span>₹{order.total_amount}</span>
        </div>
      </div>

      {needsExtra && (
        <label className="flex items-start gap-2 rounded-xl bg-amber-50 border border-amber-300 p-3 text-xs text-amber-900 cursor-pointer">
          <input
            type="checkbox"
            checked={extraChecked}
            onChange={(e) => setExtraChecked(e.target.checked)}
            className="mt-0.5 accent-[#e85d2a]"
          />
          <span>
            <strong className="inline-flex items-center gap-1">
              <AlertTriangle className="w-3.5 h-3.5" />
              High-value order confirmation:
            </strong>{' '}
            This order exceeds ₹2,000. I explicitly confirm placing this ₹{order.total_amount} order.
          </span>
        </label>
      )}

      <div className="flex items-center gap-2 pt-1">
        <button
          type="button"
          disabled={busy}
          onClick={onCancel}
          className="flex-1 rounded-xl border border-stone-300 bg-white hover:bg-stone-50 text-xs font-semibold py-2.5 transition"
        >
          Back
        </button>
        <button
          type="button"
          disabled={busy || (needsExtra && !extraChecked)}
          onClick={() => onConfirm(needsExtra ? extraChecked : false)}
          className="flex-[1.6] inline-flex items-center justify-center gap-1.5 rounded-xl bg-[#e85d2a] hover:bg-[#c94a1d] disabled:opacity-40 text-white text-xs font-semibold py-2.5 transition"
        >
          <CheckCircle2 className="w-3.5 h-3.5" />
          {busy ? 'Placing...' : 'Confirm & Place Order'}
        </button>
      </div>

      <p className="text-[10px] text-stone-400 flex items-center gap-1">
        <ShieldAlert className="w-3 h-3" />
        Order is only placed after you click Confirm.
      </p>
    </div>
  )
}
