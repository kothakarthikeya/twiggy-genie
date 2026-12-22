import type {
  Cart,
  MenuResponse,
  Order,
  Restaurant,
  ToolTraceItem,
  UserProfileInput,
} from '../types/api'

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? ''

function authHeaders(token: string): HeadersInit {
  return {
    'Content-Type': 'application/json',
    Authorization: `Bearer ${token}`,
  }
}

async function parseJsonOrThrow<T>(resp: Response): Promise<T> {
  if (!resp.ok) {
    let detail = `Request failed (${resp.status})`
    try {
      const body = await resp.json()
      if (typeof body?.detail === 'string') {
        detail = body.detail
      }
    } catch {
      // Keep default status error text.
    }
    throw new Error(detail)
  }
  return resp.json() as Promise<T>
}

export async function createEvalSession(profile: UserProfileInput): Promise<string> {
  const resp = await fetch(`${API_BASE}/api/eval/token`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      diet: profile.diet,
      allergens: profile.allergens,
      city: profile.city,
      budget: profile.budget,
      default_address: profile.default_address || null,
    }),
  })
  const data = await parseJsonOrThrow<{ token: string }>(resp)
  // Keep bearer token strictly in React memory — never console.log or render it.
  return data.token
}

export async function fetchCart(token: string): Promise<Cart> {
  const resp = await fetch(`${API_BASE}/api/v1/cart`, {
    headers: authHeaders(token),
  })
  return parseJsonOrThrow<Cart>(resp)
}

export async function addCartItem(
  token: string,
  dishId: string,
  quantity = 1,
): Promise<Cart> {
  const resp = await fetch(`${API_BASE}/api/v1/cart/items`, {
    method: 'POST',
    headers: authHeaders(token),
    body: JSON.stringify({ dish_id: dishId, quantity }),
  })
  return parseJsonOrThrow<Cart>(resp)
}

export async function updateCartItemQty(
  token: string,
  dishId: string,
  quantity: number,
): Promise<Cart> {
  const resp = await fetch(`${API_BASE}/api/v1/cart/items/${dishId}`, {
    method: 'PATCH',
    headers: authHeaders(token),
    body: JSON.stringify({ quantity }),
  })
  return parseJsonOrThrow<Cart>(resp)
}

export async function removeCartItem(token: string, dishId: string): Promise<Cart> {
  const resp = await fetch(`${API_BASE}/api/v1/cart/items/${dishId}`, {
    method: 'DELETE',
    headers: authHeaders(token),
  })
  return parseJsonOrThrow<Cart>(resp)
}

export async function fetchMenu(restaurantId: string): Promise<MenuResponse> {
  const resp = await fetch(`${API_BASE}/api/v1/restaurants/${restaurantId}/menu`)
  return parseJsonOrThrow<MenuResponse>(resp)
}

export async function previewOrderApi(
  token: string,
  deliveryAddress?: string,
): Promise<Order> {
  const resp = await fetch(`${API_BASE}/api/v1/orders/preview`, {
    method: 'POST',
    headers: authHeaders(token),
    body: JSON.stringify(deliveryAddress ? { delivery_address: deliveryAddress } : {}),
  })
  return parseJsonOrThrow<Order>(resp)
}

export async function confirmOrderApi(
  token: string,
  confirmationToken: string,
  extraConfirmation: boolean,
): Promise<Order> {
  const resp = await fetch(`${API_BASE}/api/v1/orders/confirm`, {
    method: 'POST',
    headers: authHeaders(token),
    body: JSON.stringify({
      confirmation_token: confirmationToken,
      extra_confirmation: extraConfirmation,
    }),
  })
  return parseJsonOrThrow<Order>(resp)
}

export async function fetchOrderApi(token: string, orderId: string): Promise<Order> {
  const resp = await fetch(`${API_BASE}/api/v1/orders/${orderId}`, {
    headers: authHeaders(token),
  })
  return parseJsonOrThrow<Order>(resp)
}

export async function cancelOrderApi(
  token: string,
  orderId: string,
  reason = 'Cancelled from web app',
): Promise<Order> {
  const resp = await fetch(`${API_BASE}/api/v1/orders/${orderId}/cancel`, {
    method: 'POST',
    headers: authHeaders(token),
    body: JSON.stringify({ reason }),
  })
  return parseJsonOrThrow<Order>(resp)
}

export async function clearChatSessionApi(token: string, sessionId: string): Promise<void> {
  await fetch(`${API_BASE}/api/v1/chat/sessions/${sessionId}`, {
    method: 'DELETE',
    headers: authHeaders(token),
  })
}

export interface StreamCallbacks {
  onToolStart: (ev: { tool: string; label: string }) => void
  onToolEnd: (ev: ToolTraceItem) => void
  onData: (data: {
    restaurants?: Restaurant[]
    menu?: MenuResponse
    cart?: Cart
    preview?: { confirmation_id: string; expires_at: string; requires_extra_confirmation: boolean; order: Order } | null
    order?: Order
  }) => void
  onToken: (text: string) => void
  onDone: (ev: {
    session_id: string
    message: string
    awaiting_confirmation: boolean
    confirmation_id: string | null
    requires_extra_confirmation: boolean
  }) => void
  onError: (detail: string) => void
}

export async function streamChatMessage(
  token: string,
  params: {
    message: string
    session_id?: string | null
    explicit_confirmation?: boolean
    extra_confirmation?: boolean
  },
  callbacks: StreamCallbacks,
): Promise<void> {
  const resp = await fetch(`${API_BASE}/api/v1/chat/stream`, {
    method: 'POST',
    headers: authHeaders(token),
    body: JSON.stringify(params),
  })

  if (!resp.ok || !resp.body) {
    let detail = `Chat request failed (${resp.status})`
    try {
      const json = await resp.json()
      if (json?.detail) detail = json.detail
    } catch {
      // Ignore parse error.
    }
    callbacks.onError(detail)
    return
  }

  const reader = resp.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })

    const chunks = buffer.split('\n\n')
    buffer = chunks.pop() ?? ''

    for (const chunk of chunks) {
      let eventName = 'message'
      let dataStr = ''
      for (const line of chunk.split('\n')) {
        if (line.startsWith('event: ')) eventName = line.slice(7).trim()
        else if (line.startsWith('data: ')) dataStr += line.slice(6)
      }
      if (!dataStr) continue
      const parsed = JSON.parse(dataStr)
      if (eventName === 'tool_start') callbacks.onToolStart(parsed)
      else if (eventName === 'tool_end') callbacks.onToolEnd(parsed)
      else if (eventName === 'data') callbacks.onData(parsed.data ?? parsed)
      else if (eventName === 'token') callbacks.onToken(parsed.text ?? '')
      else if (eventName === 'done') callbacks.onDone(parsed)
      else if (eventName === 'error') callbacks.onError(parsed.detail ?? 'Unknown error')
    }
  }
}
