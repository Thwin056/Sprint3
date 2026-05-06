from django.contrib import admin

from .models import Cart, CartItem, RecurringOrderItem, RecurringOrderPlan


class CartItemInline(admin.TabularInline):
    model = CartItem
    extra = 0
    readonly_fields = ['line_total']


@admin.register(Cart)
class CartAdmin(admin.ModelAdmin):
    list_display = ['customer', 'item_count', 'get_total', 'created_at', 'updated_at']
    readonly_fields = ['created_at', 'updated_at']
    inlines = [CartItemInline]


@admin.register(CartItem)
class CartItemAdmin(admin.ModelAdmin):
    list_display = ['cart', 'product', 'quantity', 'line_total']
    list_filter = ['cart__customer']


class RecurringOrderItemInline(admin.TabularInline):
    model = RecurringOrderItem
    extra = 0


@admin.register(RecurringOrderPlan)
class RecurringOrderPlanAdmin(admin.ModelAdmin):
    list_display = ['customer', 'source_order', 'frequency', 'next_delivery_date', 'is_active']
    list_filter = ['frequency', 'is_active']
    search_fields = ['customer__email', 'source_order__order_number']
    inlines = [RecurringOrderItemInline]
