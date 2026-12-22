export type DietType = 'veg' | 'egg' | 'nonveg' | 'jain'

export interface UserProfileInput {
  diet: DietType
  allergens: string[]
  city: string
  budget: number | null
  default_address: string
}

export interface Restaurant {
  id: string
  name: string
  city: string
  cuisine: string
  description: string
  rating: string
  open_hours: string
  is_open: boolean
  price_band: number
  can_accept_orders: boolean
  has_veg_options: boolean
  avg_prep_minutes: number
  estimated_travel_minutes: number
  estimated_delivery_minutes: number
  eta_source: string
}

export interface Dish {
  id: string
  restaurant_id: string
  name: string
  veg_type: 'veg' | 'egg' | 'nonveg'
  jain_friendly: boolean
  spice_level: number
  allergens: string[]
  price: number
  prep_minutes: number
  rating: string
  is_available: boolean
}

export interface MenuResponse {
  restaurant_id: string
  restaurant_name: string
  is_open: boolean
  can_accept_orders: boolean
  total_dishes: number
  dishes: Dish[]
}

export interface CartItem {
  id: string
  dish_id: string
  dish_name: string
  veg_type: string
  jain_friendly: boolean
  allergens: string[]
  prep_minutes: number
  quantity: number
  unit_price: number
  line_total: number
}

export interface Cart {
  id: string
  user_id: string
  restaurant_id: string | null
  restaurant_name: string | null
  restaurant_is_open: boolean | null
  status: string
  items: CartItem[]
  subtotal_amount: number
  delivery_fee: number
  total_amount: number
  estimated_minutes: number | null
}

export interface OrderItem {
  id: string
  dish_id: string
  dish_name_snapshot: string
  veg_type_snapshot: string
  unit_price_snapshot: number
  quantity: number
  line_total: number
}

export interface OrderConfirmation {
  id: string
  order_id: string
  confirmation_token: string
  requires_extra_confirmation: boolean
  status: 'pending' | 'confirmed' | 'rejected' | 'expired'
  confirmed_amount: number
  confirmed_address: string
  confirmation_note: string | null
  expires_at: string
  responded_at: string | null
}

export interface Order {
  id: string
  user_id: string
  restaurant_id: string
  status:
    | 'pending_confirmation'
    | 'placed'
    | 'accepted'
    | 'confirmed'
    | 'preparing'
    | 'out_for_delivery'
    | 'delivered'
    | 'cancelled'
  delivery_address: string
  subtotal_amount: number
  delivery_fee: number
  total_amount: number
  estimated_minutes: number | null
  items: OrderItem[]
  confirmation: OrderConfirmation | null
  created_at: string
}

export interface OrderPreviewPayload {
  confirmation_id: string
  expires_at: string
  requires_extra_confirmation: boolean
  order: Order
}

export interface ToolTraceItem {
  tool: string
  label: string
  status: 'running' | 'succeeded' | 'failed'
  summary?: string
}

export interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  text: string
  toolTraces?: ToolTraceItem[]
  restaurants?: Restaurant[]
  menu?: MenuResponse
  error?: boolean
}
