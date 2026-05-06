from django.test import TestCase
from django.urls import reverse

from orders.models import Order, OrderItem
from products.models import Category, Product

from .models import CustomerProfile, ProducerProfile, User


# --- Helpers ---

def make_customer(email='customer@test.com', password='Testpass99!'):
    user = User.objects.create_user(
        email=email, password=password,
        first_name='Alice', last_name='Smith', role='customer'
    )
    CustomerProfile.objects.create(user=user, delivery_address='1 Test St', postcode='BS1 1AA')
    return user


def make_producer(email='producer@test.com', password='Testpass99!'):
    user = User.objects.create_user(
        email=email, password=password,
        first_name='Bob', last_name='Jones', role='producer'
    )
    ProducerProfile.objects.create(
        user=user, business_name='Test Farm',
        business_address='Farm Lane', postcode='BS2 2BB'
    )
    return user


def make_product(producer_profile, name='Carrots', price='4.00'):
    cat, _ = Category.objects.get_or_create(name='Veg', slug='veg')
    return Product.objects.create(
        producer=producer_profile,
        category=cat,
        name=name,
        description=f'Fresh {name}',
        price=price,
        unit='kg',
        stock_quantity=10,
        availability_status='year_round',
    )


def make_order(customer, producer_profile, product, status='delivered'):
    order = Order.objects.create(
        customer=customer,
        delivery_address='1 Test St',
        delivery_date='2030-01-01',
        status=status,
    )
    OrderItem.objects.create(
        order=order,
        product=product,
        producer=producer_profile,
        product_name=product.name,
        price_at_time=product.price,
        quantity=1,
    )
    return order


# --- TC-002: Customer Registration ---

class CustomerRegistrationTests(TestCase):

    def test_customer_registration_success(self):
        """TC-002: Customer can register and is logged in immediately."""
        response = self.client.post(reverse('accounts:register_customer'), {
            'first_name': 'Alice',
            'last_name': 'Smith',
            'email': 'alice@example.com',
            'password1': 'Testpass99!',
            'password2': 'Testpass99!',
            'delivery_address': '10 Broad Street, Bristol',
            'postcode': 'BS1 1AB',
        })
        self.assertRedirects(response, reverse('home'))
        user = User.objects.get(email='alice@example.com')
        self.assertEqual(user.role, 'customer')
        self.assertTrue(CustomerProfile.objects.filter(user=user).exists())

    def test_customer_registration_password_too_short(self):
        """TC-002: Password shorter than 8 chars is rejected."""
        response = self.client.post(reverse('accounts:register_customer'), {
            'first_name': 'Alice',
            'last_name': 'Smith',
            'email': 'alice@example.com',
            'password1': 'short',
            'password2': 'short',
            'delivery_address': '10 Broad Street',
            'postcode': 'BS1 1AB',
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(email='alice@example.com').exists())

    def test_customer_registration_password_mismatch(self):
        """TC-002: Mismatched passwords rejected."""
        response = self.client.post(reverse('accounts:register_customer'), {
            'first_name': 'Alice',
            'last_name': 'Smith',
            'email': 'alice@example.com',
            'password1': 'Testpass99!',
            'password2': 'Different99!',
            'delivery_address': '10 Broad Street',
            'postcode': 'BS1 1AB',
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(email='alice@example.com').exists())

    def test_customer_registration_duplicate_email(self):
        """TC-002: Duplicate email is rejected."""
        make_customer(email='alice@example.com')
        response = self.client.post(reverse('accounts:register_customer'), {
            'first_name': 'Alice',
            'last_name': 'Smith',
            'email': 'alice@example.com',
            'password1': 'Testpass99!',
            'password2': 'Testpass99!',
            'delivery_address': '10 Broad Street',
            'postcode': 'BS1 1AB',
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(User.objects.filter(email='alice@example.com').count(), 1)


# --- TC-001: Producer Registration ---

class ProducerRegistrationTests(TestCase):

    def test_producer_registration_success(self):
        """TC-001: Producer can register with business details."""
        response = self.client.post(reverse('accounts:register_producer'), {
            'first_name': 'Bob',
            'last_name': 'Jones',
            'email': 'bob@farm.com',
            'password1': 'Farmpass99!',
            'password2': 'Farmpass99!',
            'business_name': 'Jones Farm',
            'business_address': 'Farm Lane, Bristol',
            'postcode': 'BS2 2BA',
        })
        self.assertRedirects(response, reverse('home'))
        user = User.objects.get(email='bob@farm.com')
        self.assertEqual(user.role, 'producer')
        profile = ProducerProfile.objects.get(user=user)
        self.assertEqual(profile.business_name, 'Jones Farm')

    def test_producer_registration_password_mismatch(self):
        """TC-001: Mismatched passwords rejected."""
        response = self.client.post(reverse('accounts:register_producer'), {
            'first_name': 'Bob',
            'last_name': 'Jones',
            'email': 'bob@farm.com',
            'password1': 'Farmpass99!',
            'password2': 'Different99!',
            'business_name': 'Jones Farm',
            'business_address': 'Farm Lane',
            'postcode': 'BS2 2BA',
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(email='bob@farm.com').exists())

    def test_producer_registration_duplicate_email(self):
        """TC-001: Duplicate email is rejected."""
        make_producer(email='bob@farm.com')
        response = self.client.post(reverse('accounts:register_producer'), {
            'first_name': 'Bob',
            'last_name': 'Jones',
            'email': 'bob@farm.com',
            'password1': 'Farmpass99!',
            'password2': 'Farmpass99!',
            'business_name': 'Another Farm',
            'business_address': 'Other Lane',
            'postcode': 'BS2 2BA',
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(User.objects.filter(email='bob@farm.com').count(), 1)


# --- TC-022: Authentication & Security ---

class AuthSecurityTests(TestCase):

    def setUp(self):
        self.customer = make_customer()
        self.producer = make_producer()

    def test_login_success_customer(self):
        """TC-022: Customer login redirects to home."""
        response = self.client.post(reverse('accounts:login'), {
            'email': 'customer@test.com',
            'password': 'Testpass99!',
        })
        self.assertRedirects(response, reverse('home'))

    def test_login_success_producer(self):
        """TC-022: Producer login redirects to producer dashboard."""
        response = self.client.post(reverse('accounts:login'), {
            'email': 'producer@test.com',
            'password': 'Testpass99!',
        })
        self.assertRedirects(response, reverse('products:producer_dashboard'))

    def test_login_wrong_password(self):
        """TC-022: Wrong password shows generic error (no email leak)."""
        response = self.client.post(reverse('accounts:login'), {
            'email': 'customer@test.com',
            'password': 'wrongpassword',
        })
        self.assertEqual(response.status_code, 200)
        messages = list(response.context['messages'])
        self.assertTrue(any('Invalid' in str(m) for m in messages))

    def test_login_nonexistent_email(self):
        """TC-022: Non-existent email shows same generic error as wrong password."""
        response = self.client.post(reverse('accounts:login'), {
            'email': 'nobody@example.com',
            'password': 'Testpass99!',
        })
        self.assertEqual(response.status_code, 200)
        messages = list(response.context['messages'])
        self.assertTrue(any('Invalid' in str(m) for m in messages))

    def test_logout_clears_session(self):
        """TC-022: Logout terminates session."""
        self.client.login(username='customer@test.com', password='Testpass99!')
        response = self.client.post(reverse('accounts:logout'))
        self.assertRedirects(response, reverse('home'))
        # Subsequent protected request should redirect to login
        response = self.client.get(reverse('accounts:profile'))
        self.assertRedirects(response, f"{reverse('accounts:login')}?next={reverse('accounts:profile')}")

    def test_protected_view_redirects_unauthenticated(self):
        """TC-022: Profile view redirects to login when not authenticated."""
        response = self.client.get(reverse('accounts:profile'))
        self.assertRedirects(response, f"{reverse('accounts:login')}?next={reverse('accounts:profile')}")

    def test_producer_required_blocks_customer(self):
        """TC-022: @producer_required returns 403 for a customer."""
        from django.http import HttpRequest
        from django.contrib.auth.middleware import get_user
        from .decorators import producer_required

        self.client.login(username='customer@test.com', password='Testpass99!')

        @producer_required
        def dummy_view(request):
            from django.http import HttpResponse
            return HttpResponse('ok')

        request = HttpRequest()
        request.user = self.customer
        response = dummy_view(request)
        self.assertEqual(response.status_code, 403)

    def test_customer_required_blocks_producer(self):
        """TC-022: @customer_required returns 403 for a producer."""
        from django.http import HttpRequest
        from .decorators import customer_required

        @customer_required
        def dummy_view(request):
            from django.http import HttpResponse
            return HttpResponse('ok')

        request = HttpRequest()
        request.user = self.producer
        response = dummy_view(request)
        self.assertEqual(response.status_code, 403)


class ProducerReviewTests(TestCase):

    def setUp(self):
        self.customer = make_customer()
        self.producer_user = make_producer()
        self.producer_profile = self.producer_user.producer_profile
        self.product = make_product(self.producer_profile)

    def test_customer_can_submit_review_after_delivered_order(self):
        order = make_order(self.customer, self.producer_profile, self.product, status='delivered')
        self.client.force_login(self.customer)
        response = self.client.post(
            reverse('accounts:submit_producer_review', args=[self.producer_profile.pk]),
            {
                'order_id': order.pk,
                'rating': 5,
                'comment': 'Great produce and quick delivery.',
                'next': reverse('cart:order_detail', args=[order.pk]),
            }
        )
        self.assertRedirects(response, reverse('cart:order_detail', args=[order.pk]))
        review = self.producer_profile.reviews.get()
        self.assertEqual(review.rating, 5)
        self.assertEqual(review.customer, self.customer)
        self.assertEqual(self.producer_profile.average_rating, 5.0)

    def test_customer_cannot_submit_review_before_delivery(self):
        order = make_order(self.customer, self.producer_profile, self.product, status='pending')
        self.client.force_login(self.customer)
        response = self.client.post(
            reverse('accounts:submit_producer_review', args=[self.producer_profile.pk]),
            {
                'order_id': order.pk,
                'rating': 2,
                'comment': 'Too early.',
                'next': reverse('cart:order_detail', args=[order.pk]),
            }
        )
        self.assertRedirects(response, reverse('cart:order_detail', args=[order.pk]))
        self.assertEqual(self.producer_profile.reviews.count(), 0)

    def test_producer_profile_shows_reviews(self):
        order = make_order(self.customer, self.producer_profile, self.product, status='delivered')
        self.producer_profile.reviews.create(
            customer=self.customer,
            order=order,
            rating=4,
            comment='Very fresh.',
        )
        self.client.force_login(self.producer_user)
        response = self.client.get(reverse('accounts:profile'))
        self.assertContains(response, 'Customer Reviews')
        self.assertContains(response, 'Very fresh.')
        self.assertContains(response, '4.0/5')
