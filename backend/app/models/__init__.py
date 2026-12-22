"""Export all ORM models so SQLAlchemy metadata discovers every table."""

from app.models.cart import Cart, CartItem
from app.models.catalog import Dish, Restaurant
from app.models.order import Order, OrderConfirmation, OrderItem
from app.models.user import User, UserProfile

__all__ = [
    "User",
    "UserProfile",
    "Restaurant",
    "Dish",
    "Cart",
    "CartItem",
    "Order",
    "OrderItem",
    "OrderConfirmation",
]
