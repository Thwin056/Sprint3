from decimal import Decimal
from collections import OrderedDict
from django.conf import settings
from django.db import models


class Cart(models.Model):
    customer = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='cart'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def get_total(self):
        return sum(item.line_total for item in self.items.select_related('product').all())

    def get_items_by_producer(self):
        grouped = OrderedDict()
        for item in self.items.select_related('product__producer__user').all():
            producer = item.product.producer
            if producer.id not in grouped:
                grouped[producer.id] = {
                    'producer': producer,
                    'items': [],
                    'subtotal': Decimal('0.00'),
                }
            grouped[producer.id]['items'].append(item)
            grouped[producer.id]['subtotal'] += item.line_total
        return grouped

    @property
    def item_count(self):
        return self.items.count()


class CartItem(models.Model):
    cart = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey('products.Product', on_delete=models.CASCADE)
    quantity = models.PositiveIntegerField(default=1)

    class Meta:
        unique_together = ('cart', 'product')

    @property
    def line_total(self):
        return self.product.discounted_price * self.quantity


class RecurringOrderPlan(models.Model):
    FREQUENCY_CHOICES = [
        ('weekly', 'Weekly'),
        ('biweekly', 'Every 2 Weeks'),
        ('monthly', 'Monthly'),
    ]

    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='recurring_order_plans'
    )
    source_order = models.ForeignKey(
        'orders.Order',
        on_delete=models.CASCADE,
        related_name='recurring_plans'
    )
    delivery_address = models.TextField()
    special_instructions = models.TextField(blank=True)
    frequency = models.CharField(max_length=20, choices=FREQUENCY_CHOICES)
    next_delivery_date = models.DateField()
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['next_delivery_date', '-updated_at']
        unique_together = ('customer', 'source_order')

    def __str__(self):
        return f'{self.customer.email} - {self.get_frequency_display()}'


class RecurringOrderItem(models.Model):
    plan = models.ForeignKey(
        RecurringOrderPlan,
        on_delete=models.CASCADE,
        related_name='items'
    )
    product = models.ForeignKey('products.Product', on_delete=models.SET_NULL, null=True, blank=True)
    producer = models.ForeignKey('accounts.ProducerProfile', on_delete=models.SET_NULL, null=True, blank=True)
    product_name = models.CharField(max_length=200)
    quantity = models.PositiveIntegerField()

    def __str__(self):
        return f'{self.product_name} x{self.quantity}'
