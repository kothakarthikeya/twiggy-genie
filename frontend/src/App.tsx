import { useEffect, useRef, useState } from 'react'
import {
  Send,
  ShoppingBag,
  Sparkles,
  Trash2,
  UtensilsCrossed,
  X,
} from 'lucide-react'
import { CartPanel } from './components/CartPanel'
import { DishCard } from './components/DishCard'
import { OrderPreviewCard } from './components/OrderPreviewCard'
import { OrderTracker } from './components/OrderTracker'
import { ProfileSetup } from './components/ProfileSetup'
import { RestaurantCard } from './components/RestaurantCard'
import { ToolTrace } from './components/ToolTrace'
import {
  addCartItem,
  cancelOrderApi,
  clearChatSessionApi,
  confirmOrderApi,
  createEvalSession,
  fetchCart,
  fetchMenu,
  fetchOrderApi,
  previewOrderApi,
  removeCartItem,
  streamChatMessage,
  updateCartItemQty,
} from './lib/api'
import type {
  Cart,
  ChatMessage,
  Dish,
  Order,
  OrderPreviewPayload,
  Restaurant,
  ToolTraceItem,
  UserProfileInput,
} from './types/api'

const SUGGESTED_PROMPTS = [
  'Find vegetarian food under ₹350',
  'Show top-rated open restaurants near me',
  'I want something spicy without peanuts',
  'Show me Jain-friendly options',
]

export default function App() {
  // Token stays strictly in React memory — never persisted to console or chat.
  const [token, setToken] = useState<string | null>(null)
  const [profile, setProfile] = useState<UserProfileInput | null>(null)
  const [setupLoading, setSetupLoading] = useState(false)
  const [setupError, setSetupError] = useState<string | null>(null)

  const [sessionId, setSessionId] = useState<string | null>(null)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [input, setInput] = useState('')
  const [streaming, setStreaming] = useState(false)

  const [cart, setCart] = useState<Cart | null>(null)
  const [preview, setPreview] = useState<OrderPreviewPayload | null>(null)
  const [activeOrder, setActiveOrder] = useState<Order | null>(null)
  const [panelBusy, setPanelBusy] = useState(false)
  const [panelError, setPanelError] = useState<string | null>(null)
  const [mobilePanelOpen, setMobilePanelOpen] = useState(false)

  const messagesEndRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, streaming])

  const handleStartSession = async (chosenProfile: UserProfileInput) => {
    setSetupLoading(true)
    setSetupError(null)
    try {
      const issuedToken = await createEvalSession(chosenProfile)
      setToken(issuedToken)
      setProfile(chosenProfile)
      const initialCart = await fetchCart(issuedToken)
      setCart(initialCart)
    } catch (err) {
      setSetupError(
        err instanceof Error
          ? err.message
          : 'Could not connect to Twiggy Genie backend. Make sure it is running on port 8000.',
      )
    } finally {
      setSetupLoading(false)
    }
  }

  const sendMessage = async (
    text: string,
    options?: { explicitConfirmation?: boolean; extraConfirmation?: boolean },
  ) => {
    const trimmed = text.trim()
    if (!trimmed || !token || streaming) return

    const userMsg: ChatMessage = {
      id: `u-${Date.now()}`,
      role: 'user',
      text: trimmed,
    }
    const assistantId = `a-${Date.now() + 1}`
    const assistantMsg: ChatMessage = {
      id: assistantId,
      role: 'assistant',
      text: '',
      toolTraces: [],
    }

    setMessages((prev) => [...prev, userMsg, assistantMsg])
    setInput('')
    setStreaming(true)
    setPanelError(null)

    const updateAssistant = (updater: (m: ChatMessage) => ChatMessage) => {
      setMessages((prev) => prev.map((m) => (m.id === assistantId ? updater(m) : m)))
    }

    try {
      await streamChatMessage(
        token,
        {
          message: trimmed,
          session_id: sessionId,
          explicit_confirmation: options?.explicitConfirmation,
          extra_confirmation: options?.extraConfirmation,
        },
        {
          onToolStart: (ev) => {
            updateAssistant((m) => ({
              ...m,
              toolTraces: [
                ...(m.toolTraces ?? []),
                { tool: ev.tool, label: ev.label, status: 'running' },
              ],
            }))
          },
          onToolEnd: (ev: ToolTraceItem) => {
            updateAssistant((m) => {
              const list = [...(m.toolTraces ?? [])]
              const idx = [...list].reverse().findIndex((t) => t.tool === ev.tool && t.status === 'running')
              if (idx !== -1) {
                const realIdx = list.length - 1 - idx
                list[realIdx] = {
                  tool: ev.tool,
                  label: ev.label,
                  status: ev.status,
                  summary: ev.summary,
                }
              } else {
                list.push(ev)
              }
              return { ...m, toolTraces: list }
            })
          },
          onData: (data) => {
            if (data.restaurants) {
              updateAssistant((m) => ({ ...m, restaurants: data.restaurants }))
            }
            if (data.menu) {
              updateAssistant((m) => ({ ...m, menu: data.menu }))
            }
            if (data.cart) setCart(data.cart)
            if (data.preview !== undefined) setPreview(data.preview)
            if (data.order) {
              setActiveOrder(data.order)
              if (data.order.status === 'placed') {
                fetchCart(token).then(setCart).catch(() => {})
              }
            }
          },
          onToken: (chunk) => {
            updateAssistant((m) => ({ ...m, text: m.text + chunk }))
          },
          onDone: (ev) => {
            setSessionId(ev.session_id)
            if (ev.message) {
              updateAssistant((m) => ({ ...m, text: ev.message }))
            }
            fetchCart(token).then(setCart).catch(() => {})
          },
          onError: (detail) => {
            updateAssistant((m) => ({
              ...m,
              error: true,
              text: detail,
            }))
          },
        },
      )
    } catch (err) {
      updateAssistant((m) => ({
        ...m,
        error: true,
        text: err instanceof Error ? err.message : 'Something went wrong while chatting.',
      }))
    } finally {
      setStreaming(false)
    }
  }

  const handleClearChat = async () => {
    if (token && sessionId) {
      await clearChatSessionApi(token, sessionId).catch(() => {})
    }
    setMessages([])
    setSessionId(null)
    setPreview(null)
  }

  const handleViewMenu = async (restaurant: Restaurant) => {
    setPanelError(null)
    try {
      const menu = await fetchMenu(restaurant.id)
      setMessages((prev) => [
        ...prev,
        {
          id: `menu-${Date.now()}`,
          role: 'assistant',
          text: `Here is the menu for ${restaurant.name}${restaurant.is_open ? '' : ' (currently closed — ordering disabled)'}.`,
          menu,
        },
      ])
    } catch (err) {
      setPanelError(err instanceof Error ? err.message : 'Failed to load menu.')
    }
  }

  const handleAddDish = async (dish: Dish) => {
    if (!token) return
    setPanelBusy(true)
    setPanelError(null)
    try {
      const updated = await addCartItem(token, dish.id, 1)
      setCart(updated)
      setPreview(null)
    } catch (err) {
      setPanelError(err instanceof Error ? err.message : 'Could not add dish.')
    } finally {
      setPanelBusy(false)
    }
  }

  const handleUpdateQty = async (dishId: string, qty: number) => {
    if (!token) return
    setPanelBusy(true)
    setPanelError(null)
    try {
      const updated = await updateCartItemQty(token, dishId, qty)
      setCart(updated)
      setPreview(null)
    } catch (err) {
      setPanelError(err instanceof Error ? err.message : 'Could not update quantity.')
    } finally {
      setPanelBusy(false)
    }
  }

  const handleRemoveItem = async (dishId: string) => {
    if (!token) return
    setPanelBusy(true)
    setPanelError(null)
    try {
      const updated = await removeCartItem(token, dishId)
      setCart(updated)
      setPreview(null)
    } catch (err) {
      setPanelError(err instanceof Error ? err.message : 'Could not remove item.')
    } finally {
      setPanelBusy(false)
    }
  }

  const handlePreviewOrder = async () => {
    if (!token) return
    setPanelBusy(true)
    setPanelError(null)
    try {
      const order = await previewOrderApi(token, profile?.default_address)
      const conf = order.confirmation
      if (!conf) throw new Error('Order confirmation token was not returned.')
      setPreview({
        confirmation_id: conf.confirmation_token,
        expires_at: conf.expires_at,
        requires_extra_confirmation: conf.requires_extra_confirmation,
        order,
      })
    } catch (err) {
      setPanelError(err instanceof Error ? err.message : 'Could not preview order.')
    } finally {
      setPanelBusy(false)
    }
  }

  const handleConfirmOrder = async (extraConfirmed: boolean) => {
    if (!token || !preview) return
    setPanelBusy(true)
    setPanelError(null)
    try {
      const placed = await confirmOrderApi(token, preview.confirmation_id, extraConfirmed)
      setActiveOrder(placed)
      setPreview(null)
      const refreshedCart = await fetchCart(token)
      setCart(refreshedCart)
      setMessages((prev) => [
        ...prev,
        {
          id: `ord-${Date.now()}`,
          role: 'assistant',
          text: `Order confirmed! Your order #${placed.id.slice(0, 8)} for ₹${placed.total_amount} is now placed.`,
        },
      ])
    } catch (err) {
      setPanelError(err instanceof Error ? err.message : 'Could not place order.')
    } finally {
      setPanelBusy(false)
    }
  }

  const handleRefreshOrder = async () => {
    if (!token || !activeOrder) return
    setPanelBusy(true)
    setPanelError(null)
    try {
      const latest = await fetchOrderApi(token, activeOrder.id)
      setActiveOrder(latest)
    } catch (err) {
      setPanelError(err instanceof Error ? err.message : 'Could not refresh order.')
    } finally {
      setPanelBusy(false)
    }
  }

  const handleCancelOrder = async () => {
    if (!token || !activeOrder) return
    setPanelBusy(true)
    setPanelError(null)
    try {
      const cancelled = await cancelOrderApi(token, activeOrder.id)
      setActiveOrder(cancelled)
    } catch (err) {
      setPanelError(err instanceof Error ? err.message : 'Could not cancel order.')
    } finally {
      setPanelBusy(false)
    }
  }

  if (!token || !profile) {
    return (
      <ProfileSetup
        onStart={handleStartSession}
        loading={setupLoading}
        error={setupError}
      />
    )
  }

  const cartCount = (cart?.items ?? []).reduce((acc, item) => acc + item.quantity, 0)

  const sidebarContent = (
    <div className="flex flex-col h-full">
      <div className="flex items-center justify-between pb-3 mb-3 border-b border-stone-200">
        <div className="flex items-center gap-2">
          <ShoppingBag className="w-4 h-4 text-[#e85d2a]" />
          <h2 className="text-sm font-bold text-stone-900">
            {preview ? 'Order Confirmation' : activeOrder ? 'Order Tracking' : 'Your Cart'}
          </h2>
        </div>
        <button
          type="button"
          onClick={() => setMobilePanelOpen(false)}
          className="lg:hidden p-1 text-stone-500 hover:text-stone-900"
          aria-label="Close panel"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      {panelError && (
        <div className="mb-3 rounded-xl bg-red-50 border border-red-200 px-3 py-2 text-xs text-red-700">
          {panelError}
        </div>
      )}

      {preview ? (
        <OrderPreviewCard
          preview={preview}
          busy={panelBusy}
          onConfirm={handleConfirmOrder}
          onCancel={() => setPreview(null)}
        />
      ) : (
        <div className="flex-1 overflow-y-auto scrollbar-thin space-y-4">
          {activeOrder && (
            <OrderTracker
              order={activeOrder}
              busy={panelBusy}
              onRefresh={handleRefreshOrder}
              onCancel={handleCancelOrder}
            />
          )}
          <CartPanel
            cart={cart}
            busy={panelBusy}
            onUpdateQty={handleUpdateQty}
            onRemove={handleRemoveItem}
            onPreviewOrder={handlePreviewOrder}
          />
        </div>
      )}
    </div>
  )

  return (
    <div className="h-screen flex flex-col bg-[#faf8f5]">
      {/* Header */}
      <header className="h-16 bg-white border-b border-stone-200 px-4 lg:px-6 flex items-center justify-between shrink-0">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-[#e85d2a] text-white flex items-center justify-center">
            <UtensilsCrossed className="w-4 h-4" />
          </div>
          <div>
            <h1 className="text-base font-bold leading-none text-stone-900">Twiggy Genie</h1>
            <p className="text-[11px] text-stone-500 mt-1">
              {profile.city} · {profile.diet.toUpperCase()}
              {profile.allergens.length > 0 && ` · No ${profile.allergens.join(', ')}`}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={handleClearChat}
            className="inline-flex items-center gap-1.5 text-xs font-medium text-stone-600 hover:text-stone-900 border border-stone-200 bg-white hover:bg-stone-50 rounded-xl px-3 py-2 transition"
          >
            <Trash2 className="w-3.5 h-3.5" />
            <span className="hidden sm:inline">Clear Chat</span>
          </button>

          <button
            type="button"
            onClick={() => setMobilePanelOpen(true)}
            className="lg:hidden inline-flex items-center gap-1.5 text-xs font-semibold text-white bg-stone-900 rounded-xl px-3 py-2"
          >
            <ShoppingBag className="w-3.5 h-3.5" />
            <span>{cartCount}</span>
          </button>
        </div>
      </header>

      {/* Main layout */}
      <div className="flex-1 flex overflow-hidden">
        {/* Chat Column */}
        <main className="flex-1 flex flex-col min-w-0">
          <div className="flex-1 overflow-y-auto scrollbar-thin px-4 lg:px-8 py-6">
            <div className="max-w-3xl mx-auto space-y-5">
              {messages.length === 0 && (
                <div className="text-center py-10">
                  <div className="w-14 h-14 rounded-2xl bg-[#fff1eb] text-[#e85d2a] mx-auto flex items-center justify-center mb-4">
                    <Sparkles className="w-7 h-7" />
                  </div>
                  <h2 className="text-xl font-bold text-stone-900">
                    What are you craving today?
                  </h2>
                  <p className="text-sm text-stone-500 mt-1.5 max-w-md mx-auto">
                    Ask in natural language. Genie searches real menus, checks your allergens,
                    and never places an order without your confirmation.
                  </p>
                  <div className="mt-6 flex flex-wrap justify-center gap-2">
                    {SUGGESTED_PROMPTS.map((prompt) => (
                      <button
                        key={prompt}
                        type="button"
                        onClick={() => sendMessage(prompt)}
                        className="rounded-full border border-stone-200 bg-white hover:border-[#e85d2a]/50 hover:bg-[#fff1eb] text-xs font-medium text-stone-700 px-4 py-2 transition shadow-xs"
                      >
                        {prompt}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {messages.map((msg) => (
                <div
                  key={msg.id}
                  className={`flex flex-col ${
                    msg.role === 'user' ? 'items-end' : 'items-start'
                  }`}
                >
                  {msg.role === 'assistant' && msg.toolTraces && msg.toolTraces.length > 0 && (
                    <ToolTrace traces={msg.toolTraces} />
                  )}

                  {(msg.text || msg.error) && (
                    <div
                      className={`max-w-[85%] rounded-2xl px-4 py-3 text-sm leading-relaxed whitespace-pre-wrap ${
                        msg.role === 'user'
                          ? 'bg-stone-900 text-white rounded-br-sm'
                          : msg.error
                            ? 'bg-red-50 border border-red-200 text-red-700 rounded-bl-sm'
                            : 'bg-white border border-stone-200 text-stone-800 rounded-bl-sm shadow-xs'
                      }`}
                    >
                      {msg.text}
                    </div>
                  )}

                  {msg.restaurants && msg.restaurants.length > 0 && (
                    <div className="w-full mt-3 grid grid-cols-1 sm:grid-cols-2 gap-3">
                      {msg.restaurants.map((r) => (
                        <RestaurantCard
                          key={r.id}
                          restaurant={r}
                          onViewMenu={handleViewMenu}
                        />
                      ))}
                    </div>
                  )}

                  {msg.menu && (
                    <div className="w-full mt-3">
                      <p className="text-xs font-semibold text-stone-600 mb-2">
                        {msg.menu.restaurant_name} Menu ({msg.menu.total_dishes} dishes)
                      </p>
                      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                        {msg.menu.dishes.slice(0, 9).map((d) => (
                          <DishCard
                            key={d.id}
                            dish={d}
                            disabled={panelBusy || !msg.menu?.can_accept_orders}
                            onAdd={handleAddDish}
                          />
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              ))}
              <div ref={messagesEndRef} />
            </div>
          </div>

          {/* Chat Input */}
          <div className="border-t border-stone-200 bg-white px-4 lg:px-8 py-3.5 shrink-0">
            <form
              onSubmit={(e) => {
                e.preventDefault()
                sendMessage(input)
              }}
              className="max-w-3xl mx-auto flex items-center gap-2"
            >
              <input
                type="text"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                disabled={streaming}
                placeholder="Ask Genie: 'Find veg dosa in Bengaluru under ₹350' or 'Make it two'"
                className="flex-1 rounded-2xl border border-stone-300 bg-stone-50 focus:bg-white px-4 py-3 text-sm focus:border-[#e85d2a] focus:outline-none focus:ring-2 focus:ring-[#e85d2a]/20"
              />
              <button
                type="submit"
                disabled={streaming || !input.trim()}
                className="inline-flex items-center justify-center w-11 h-11 rounded-2xl bg-[#e85d2a] hover:bg-[#c94a1d] disabled:opacity-40 text-white transition shrink-0"
                aria-label="Send message"
              >
                <Send className="w-4 h-4" />
              </button>
            </form>
          </div>
        </main>

        {/* Desktop Cart / Order Sidebar */}
        <aside className="hidden lg:flex w-88 xl:w-96 border-l border-stone-200 bg-white p-5 flex-col shrink-0">
          {sidebarContent}
        </aside>
      </div>

      {/* Mobile Drawer */}
      {mobilePanelOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex justify-end bg-black/30">
          <div className="w-full max-w-sm bg-white h-full p-5 shadow-2xl">
            {sidebarContent}
          </div>
        </div>
      )}
    </div>
  )
}
