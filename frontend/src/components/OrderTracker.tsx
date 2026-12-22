import { CheckCircle2, RefreshCw, XCircle } from 'lucide-react'
import type { Order } from '../types/api'

const STEPS = [
  { key: 'placed', label: 'Placed' },
  { key: 'accepted', label: 'Accepted' },
  { key: 'preparing', label: 'Preparing' },
  { key: 'out_for_delivery', label: 'Out for Delivery' },
  { key: 'delivered', label: 'Delivered' },
]

const CANCELLABLE = new Set(['pending_confirmation', 'placed', 'accepted'])

interface OrderTrackerProps {
  order: Order
  busy: boolean
  onRefresh: () => void
  onCancel: () => void
}

export function OrderTracker({ order, busy, onRefresh, onCancel }: OrderTrackerProps) {
  const isCancelled = order.status === 'cancelled'
  const currentIdx = STEPS.findIndex((s) => s.key === order.status)

  return (
    <div className="bg-white border border-stone-200 rounded-2xl p-4 space-y-4">
      <div className="flex items-start justify-between gap-2">
        <div>
          <p className="text-[11px] uppercase tracking-wide text-stone-400 font-semibold">
            Order #{order.id.slice(0, 8)}
          </p>
          <p className="text-sm font-bold text-stone-900 mt-0.5 capitalize">
            {order.status.replace(/_/g, ' ')}
          </p>
        </div>
        <button
          type="button"
          disabled={busy}
          onClick={onRefresh}
          className="inline-flex items-center gap-1 text-[11px] font-medium text-stone-600 hover:text-stone-900 border border-stone-200 rounded-lg px-2 py-1"
        >
          <RefreshCw className={`w-3 h-3 ${busy ? 'animate-spin' : ''}`} />
          Refresh
        </button>
      </div>

      {isCancelled ? (
        <div className="rounded-xl bg-red-50 border border-red-200 p-3 flex items-center gap-2 text-xs text-red-700">
          <XCircle className="w-4 h-4 shrink-0" />
          <span>This order has been cancelled.</span>
        </div>
      ) : (
        <div className="space-y-2">
          {STEPS.map((step, idx) => {
            const done = currentIdx >= idx
            return (
              <div key={step.key} className="flex items-center gap-2.5 text-xs">
                <CheckCircle2
                  className={`w-4 h-4 shrink-0 ${
                    done ? 'text-[#1e8e5a]' : 'text-stone-300'
                  }`}
                />
                <span className={done ? 'font-semibold text-stone-900' : 'text-stone-400'}>
                  {step.label}
                </span>
              </div>
            )
          })}
        </div>
      )}

      <div className="border-t border-stone-100 pt-3 text-xs space-y-1">
        {order.items.map((item) => (
          <div key={item.id} className="flex justify-between text-stone-600">
            <span>
              {item.quantity} × {item.dish_name_snapshot}
            </span>
            <span>₹{item.line_total}</span>
          </div>
        ))}
        <div className="flex justify-between font-bold text-stone-900 pt-1.5 border-t border-stone-100">
          <span>Total</span>
          <span>₹{order.total_amount}</span>
        </div>
      </div>

      {CANCELLABLE.has(order.status) && (
        <button
          type="button"
          disabled={busy}
          onClick={onCancel}
          className="w-full rounded-xl border border-red-200 bg-red-50 hover:bg-red-100 text-red-700 text-xs font-semibold py-2 transition"
        >
          Cancel Order
        </button>
      )}
    </div>
  )
}
