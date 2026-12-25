export type DietType = "veg" | "jain" | "eggetarian" | "nonveg";
export type VegType = "veg" | "egg" | "nonveg";
export type OrderStatus =
  | "PLACED"
  | "ACCEPTED"
  | "PREPARING"
  | "OUT_FOR_DELIVERY"
  | "DELIVERED"
  | "CANCELLED";

export const SUPPORTED_CITIES = [
  "Bengaluru",
  "Chennai",
  "Delhi",
  "Hyderabad",
  "Mumbai",
  "Pune",
] as const;

export const DATASET_ALLERGENS = [
  "dairy",
  "egg",
  "gluten",
  "peanut",
  "shellfish",
  "soy",
  "tree_nut",
] as const;

export const ORDER_STAGES: readonly OrderStatus[] = [
  "PLACED",
  "ACCEPTED",
  "PREPARING",
  "OUT_FOR_DELIVERY",
  "DELIVERED",
] as const;

export interface UserProfile {
  id: string;
  email: string;
  name: string;
  diet: DietType;
  allergens: string[];
  city: string;
  address: string;
  lat: number;
  lng: number;
  budget: number | null;
  is_eval: boolean;
  created_at: string;
}

export interface AuthResponse {
  token: string;
  token_type: string;
  user: UserProfile;
}

export interface SignupPayload {
  email: string;
  name: string;
  password: string;
  diet: DietType;
  allergens: string[];
  city: string;
  address?: string;
  budget?: number | null;
}

export interface EvalTokenPayload {
  diet: DietType;
  allergens: string[];
  city: string;
  budget: number | null;
}

export interface CartItem {
  id: number;
  user_id: string;
  dish_id: string;
  restaurant_id: string;
  dish_name: string;
  restaurant_name: string;
  veg_type: VegType;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  unit_price: number;
  prep_minutes: number;
  quantity: number;
  line_total: number;
}

export interface CartView {
  user_id: string;
  items: CartItem[];
  item_count: number;
  subtotal: number;
  delivery_fee: number;
  total_amount: number;
  restaurant_id: string | null;
  restaurant_name: string | null;
  distance_km: number | null;
  travel_minutes: number | null;
  eta_minutes: number | null;
  cart_hash: string | null;
}

export interface OrderItem {
  id: number;
  order_id: string;
  dish_id: string;
  dish_name: string;
  veg_type: VegType;
  unit_price: number;
  quantity: number;
  line_total: number;
}

export interface Order {
  id: string;
  user_id: string;
  restaurant_id: string;
  restaurant_name: string | null;
  confirmation_id: string | null;
  status: OrderStatus;
  can_cancel: boolean;
  subtotal: number;
  delivery_fee: number;
  total_amount: number;
  delivery_address: string;
  estimated_minutes: number;
  items: OrderItem[];
  created_at: string;
  updated_at: string;
}

export interface OrderPreview {
  confirmation_id: string;
  expires_at: string;
  restaurant_id: string;
  restaurant_name: string;
  items: CartItem[];
  item_count: number;
  subtotal: number;
  delivery_fee: number;
  total_amount: number;
  distance_km: number | null;
  eta_minutes: number | null;
  delivery_address: string;
  requires_high_value_confirm: boolean;
  high_value_message: string | null;
}

export interface ToolTrace {
  id: string;
  name: string;
  args: Record<string, unknown>;
  ok?: boolean;
  summary?: string;
}

export interface SuggestedDish {
  id: string;
  name: string;
  restaurant_id: string;
  restaurant_name: string;
  cuisine: string;
  price: number;
  spice_level: number;
  prep_minutes: number;
  eta_minutes: number | null;
  distance_km: number | null;
  rating: number;
  veg_type: VegType;
  jain_friendly: boolean;
}

export interface ChatMeta {
  session_id: string;
  tool_calls_count: number;
  latency_ms: number;
  estimated_cost_usd: number;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  toolTraces?: ToolTrace[];
  suggestedDishes?: SuggestedDish[];
  meta?: ChatMeta;
  isStreaming?: boolean;
  timestamp: string;
}
