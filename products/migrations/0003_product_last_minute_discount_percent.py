from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('products', '0002_product_low_stock_threshold'),
    ]

    operations = [
        migrations.AddField(
            model_name='product',
            name='last_minute_discount_percent',
            field=models.PositiveIntegerField(default=20),
        ),
    ]
