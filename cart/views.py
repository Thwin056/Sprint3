from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import F
from django.db import transaction
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.forms import ProducerReviewForm
from accounts.models import ProducerReview
from accounts.decorators import customer_required
from orders.models import Order, OrderItem, Payment
from products.models import Product

from .forms import CheckoutForm, RecurringOrderForm
from .models import Cart, CartItem, RecurringOrderItem, RecurringOrderPlan


def _frequency_delta(frequency):
    if frequency == 'weekly':
        return timedelta(days=7)
    if frequency == 'biweekly':
        return timedelta(days=14)
    return timedelta(days=30)


def _next_future_delivery_date(start_date, frequency):
    today = timezone.localdate()
    next_date = start_date
    while next_date <= today:
        next_date += _frequency_delta(frequency)
    return next_date


def _create_order_from_items(customer, line_items, delivery_address, delivery_date, special_instructions=''):
    locked_products = {
        product.pk: product
        for product in Product.objects.select_for_update().filter(
            pk__in=[product.pk for product, _ in line_items if product is not None]
        )
    }

    unavailable = []
    normalized_items = []
    for product, quantity in line_items:
        locked_product = None if product is None else locked_products.get(product.pk)
        if (
            locked_product is None or
            not locked_product.is_available or
            quantity > locked_product.stock_quantity
        ):
            unavailable.append(product.name if product else 'Unavailable product')
            continue
        normalized_items.append((locked_product, quantity))

    if unavailable:
        return None, unavailable

    order = Order.objects.create(
        customer=customer,
        delivery_address=delivery_address,
        delivery_date=delivery_date,
        special_instructions=special_instructions,
        status='pending',
    )

    for product, quantity in normalized_items:
        OrderItem.objects.create(
            order=order,
            product=product,
            producer=product.producer,
            product_name=product.name,
            price_at_time=product.discounted_price,
            quantity=quantity,
        )
        Product.objects.filter(pk=product.pk).update(
            stock_quantity=F('stock_quantity') - quantity
        )

    Payment.objects.create(
        order=order,
        amount=order.total,
        commission=order.commission_amount,
        producer_amount=order.producer_payment,
    )
    return order, []


def _process_due_recurring_orders(request):
    if not request.user.is_authenticated or request.user.role != 'customer':
        return

    due_plans = list(
        RecurringOrderPlan.objects.filter(
            customer=request.user,
            is_active=True,
            next_delivery_date__lte=timezone.localdate(),
        ).prefetch_related('items__product')
    )
    if not due_plans:
        return

    created_count = 0
    skipped = []
    min_delivery_date = (timezone.now() + timedelta(hours=48)).date()

    with transaction.atomic():
        for plan in due_plans:
            line_items = [(item.product, item.quantity) for item in plan.items.all()]
            delivery_date = max(plan.next_delivery_date, min_delivery_date)
            order, unavailable = _create_order_from_items(
                request.user,
                line_items,
                plan.delivery_address,
                delivery_date,
                plan.special_instructions,
            )
            if unavailable:
                skipped.append(plan.source_order.order_number)
                continue

            created_count += 1
            plan.next_delivery_date = _next_future_delivery_date(
                plan.next_delivery_date + _frequency_delta(plan.frequency),
                plan.frequency,
            )
            plan.save(update_fields=['next_delivery_date', 'updated_at'])

    if created_count:
        messages.success(
            request,
            f'{created_count} recurring order(s) were placed automatically for you.'
        )
    if skipped:
        messages.warning(
            request,
            'Some recurring orders could not be placed because stock changed: '
            + ', '.join(skipped)
        )


@login_required
def cart_detail(request):
    if request.user.role != 'customer':
        return HttpResponseForbidden("Only customers have a cart.")
    _process_due_recurring_orders(request)
    cart, _ = Cart.objects.get_or_create(customer=request.user)
    return render(request, 'cart/cart_detail.html', {
        'cart': cart,
        'grouped': cart.get_items_by_producer(),
        'total': cart.get_total(),
    })


@customer_required
def add_to_cart(request, product_id):
    if request.method != 'POST':
        return redirect('products:product_detail', pk=product_id)

    product = get_object_or_404(Product, pk=product_id)

    if not product.is_available:
        messages.error(request, f'"{product.name}" is not currently available.')
        return redirect('products:product_detail', pk=product_id)

    try:
        qty = max(1, int(request.POST.get('quantity', 1)))
    except (ValueError, TypeError):
        qty = 1

    if qty > product.stock_quantity:
        messages.error(request, f'Only {product.stock_quantity} units available.')
        return redirect('products:product_detail', pk=product_id)

    cart, _ = Cart.objects.get_or_create(customer=request.user)
    item, created = CartItem.objects.get_or_create(cart=cart, product=product)
    if not created:
        item.quantity = min(item.quantity + qty, product.stock_quantity)
    else:
        item.quantity = qty
    item.save()

    messages.success(request, f'"{product.name}" added to your cart.')
    return redirect('products:product_detail', pk=product_id)


@customer_required
def update_cart(request, item_id):
    if request.method != 'POST':
        return redirect('cart:cart_detail')

    item = get_object_or_404(CartItem, pk=item_id, cart__customer=request.user)

    try:
        qty = int(request.POST.get('quantity', 1))
    except (ValueError, TypeError):
        qty = 1

    if qty <= 0:
        item.delete()
        messages.info(request, 'Item removed from cart.')
    else:
        item.quantity = min(qty, item.product.stock_quantity)
        item.save()

    return redirect('cart:cart_detail')


@customer_required
def remove_from_cart(request, item_id):
    if request.method != 'POST':
        return redirect('cart:cart_detail')

    item = get_object_or_404(CartItem, pk=item_id, cart__customer=request.user)
    product_name = item.product.name
    item.delete()
    messages.info(request, f'"{product_name}" removed from cart.')
    return redirect('cart:cart_detail')


@customer_required
def checkout(request):
    cart, _ = Cart.objects.get_or_create(customer=request.user)
    cart_items = list(cart.items.select_related('product__producer').all())

    if not cart_items:
        messages.warning(request, 'Your cart is empty.')
        return redirect('cart:cart_detail')

    initial = {}
    try:
        initial['delivery_address'] = request.user.customer_profile.delivery_address
    except Exception:
        pass

    if request.method == 'POST':
        form = CheckoutForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                order, unavailable = _create_order_from_items(
                    request.user,
                    [(item.product, item.quantity) for item in cart_items],
                    form.cleaned_data['delivery_address'],
                    form.cleaned_data['delivery_date'],
                    form.cleaned_data.get('special_instructions', ''),
                )
                if unavailable:
                    names = ', '.join(unavailable)
                    messages.error(
                        request,
                        f'The following items are no longer available: {names}. '
                        'Please update your cart.'
                    )
                    return redirect('cart:cart_detail')

                cart.items.all().delete()

            return redirect('cart:order_confirmation', order_id=order.pk)
    else:
        form = CheckoutForm(initial=initial)

    return render(request, 'cart/checkout.html', {
        'form': form,
        'cart': cart,
        'cart_items': cart_items,
        'total': cart.get_total(),
    })


@customer_required
def order_confirmation(request, order_id):
    order = get_object_or_404(Order, pk=order_id, customer=request.user)
    return render(request, 'cart/order_confirmation.html', {'order': order})


@customer_required
def order_history(request):
    _process_due_recurring_orders(request)
    orders = Order.objects.filter(customer=request.user).prefetch_related('items')
    recurring_plans = RecurringOrderPlan.objects.filter(customer=request.user).select_related('source_order')
    paginator = Paginator(orders, 10)
    page = paginator.get_page(request.GET.get('page'))
    return render(request, 'cart/order_history.html', {
        'page_obj': page,
        'recurring_plans': recurring_plans,
    })


@customer_required
def order_detail_customer(request, order_id):
    _process_due_recurring_orders(request)
    order = get_object_or_404(Order, pk=order_id, customer=request.user)
    producer_reviews = {
        review.producer_id: review
        for review in ProducerReview.objects.filter(
            customer=request.user,
            producer_id__in=order.items.values_list('producer_id', flat=True),
        )
    }
    producer_sections = []
    seen = set()
    for item in order.items.select_related('producer').all():
        if item.producer_id in seen or item.producer_id is None:
            continue
        seen.add(item.producer_id)
        producer_sections.append({
            'producer': item.producer,
            'items': order.items.filter(producer=item.producer).select_related('product'),
            'review': producer_reviews.get(item.producer_id),
            'review_form': ProducerReviewForm(instance=producer_reviews.get(item.producer_id)),
        })

    return render(request, 'cart/order_detail.html', {
        'order': order,
        'producer_sections': producer_sections,
        'recurring_form': RecurringOrderForm(initial={
            'frequency': 'weekly',
            'next_delivery_date': (timezone.now() + timedelta(days=7)).date(),
        }),
        'recurring_plan': RecurringOrderPlan.objects.filter(
            customer=request.user,
            source_order=order,
        ).first(),
    })


@customer_required
def reorder(request, order_id):
    if request.method != 'POST':
        return redirect('cart:order_history')

    order = get_object_or_404(Order, pk=order_id, customer=request.user)
    cart, _ = Cart.objects.get_or_create(customer=request.user)

    added = 0
    skipped = 0
    for order_item in order.items.select_related('product').all():
        product = order_item.product
        if product is None or not product.is_available:
            skipped += 1
            continue
        qty = min(order_item.quantity, product.stock_quantity)
        cart_item, created = CartItem.objects.get_or_create(cart=cart, product=product)
        if created:
            cart_item.quantity = qty
        else:
            cart_item.quantity = min(cart_item.quantity + qty, product.stock_quantity)
        cart_item.save()
        added += 1

    if added:
        messages.success(request, f'Added {added} item(s) to your cart.')
    if skipped:
        messages.warning(request, f'{skipped} item(s) were skipped (no longer available).')

    return redirect('cart:cart_detail')


@customer_required
def create_recurring_order(request, order_id):
    if request.method != 'POST':
        return redirect('cart:order_detail', order_id=order_id)

    order = get_object_or_404(Order, pk=order_id, customer=request.user, status='delivered')
    form = RecurringOrderForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Please choose a valid recurring schedule.')
        return redirect('cart:order_detail', order_id=order.pk)

    plan, _ = RecurringOrderPlan.objects.update_or_create(
        customer=request.user,
        source_order=order,
        defaults={
            'delivery_address': order.delivery_address,
            'special_instructions': order.special_instructions,
            'frequency': form.cleaned_data['frequency'],
            'next_delivery_date': form.cleaned_data['next_delivery_date'],
            'is_active': True,
        }
    )
    plan.items.all().delete()
    RecurringOrderItem.objects.bulk_create([
        RecurringOrderItem(
            plan=plan,
            product=item.product,
            producer=item.producer,
            product_name=item.product_name,
            quantity=item.quantity,
        )
        for item in order.items.all()
    ])
    messages.success(request, 'Recurring order plan saved.')
    return redirect('cart:order_detail', order_id=order.pk)


@customer_required
def toggle_recurring_order(request, plan_id):
    if request.method != 'POST':
        return redirect('cart:order_history')

    plan = get_object_or_404(RecurringOrderPlan, pk=plan_id, customer=request.user)
    plan.is_active = not plan.is_active
    plan.save(update_fields=['is_active', 'updated_at'])
    if plan.is_active:
        messages.success(request, 'Recurring order reactivated.')
    else:
        messages.info(request, 'Recurring order paused.')
    return redirect('cart:order_history')
