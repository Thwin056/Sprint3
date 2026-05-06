from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models
from django.db.models import Avg


class UserManager(BaseUserManager):
    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError('Email address is required')
        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('role', 'admin')
        return self.create_user(email, password, **extra_fields)


class User(AbstractUser):
    ROLE_CHOICES = [
        ('customer', 'Customer'),
        ('producer', 'Producer'),
        ('admin', 'Admin'),
    ]
    username = None
    email = models.EmailField(unique=True)
    role = models.CharField(max_length=20, choices=ROLE_CHOICES)
    phone = models.CharField(max_length=20, blank=True)

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['first_name', 'last_name']

    objects = UserManager()


class CustomerProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='customer_profile')
    delivery_address = models.TextField()
    postcode = models.CharField(max_length=10)


class ProducerProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='producer_profile')
    business_name = models.CharField(max_length=200)
    business_address = models.TextField()
    postcode = models.CharField(max_length=10)
    description = models.TextField(blank=True)

    @property
    def average_rating(self):
        value = self.reviews.aggregate(avg=Avg('rating'))['avg']
        return round(value or 0, 1)

    @property
    def rating_count(self):
        return self.reviews.count()

    @property
    def rounded_rating(self):
        if self.rating_count == 0:
            return 0
        return min(5, max(1, round(self.average_rating)))

    @property
    def star_display(self):
        filled = '★' * self.rounded_rating
        empty = '☆' * (5 - self.rounded_rating)
        return filled + empty


class ProducerReview(models.Model):
    producer = models.ForeignKey(ProducerProfile, on_delete=models.CASCADE, related_name='reviews')
    customer = models.ForeignKey(User, on_delete=models.CASCADE, related_name='producer_reviews')
    order = models.ForeignKey('orders.Order', on_delete=models.SET_NULL, null=True, blank=True, related_name='producer_reviews')
    rating = models.PositiveSmallIntegerField()
    comment = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']
        unique_together = ('producer', 'customer')

    def __str__(self):
        return f'{self.producer.business_name}: {self.rating}/5'

    @property
    def star_display(self):
        filled = '★' * self.rating
        empty = '☆' * (5 - self.rating)
        return filled + empty
