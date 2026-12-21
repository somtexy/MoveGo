from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ('rides', '0003_ride_payment'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.AddField(model_name='ride', name='passenger_offer_kobo',
                            field=models.PositiveBigIntegerField(blank=True, null=True)),
        migrations.AddField(model_name='ride', name='agreed_fare_kobo',
                            field=models.PositiveBigIntegerField(blank=True, null=True)),
        migrations.AddField(model_name='ride', name='bidding_status',
                            field=models.CharField(choices=[('none', 'No bidding'), ('open', 'Bidding open'),
                                                            ('closed', 'Price agreed'), ('cancelled', 'Bidding cancelled'),
                                                            ('expired', 'Bidding expired')],
                                                   db_index=True, default='none', max_length=12)),
        migrations.AddField(model_name='ride', name='bidding_expires_at',
                            field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name='ride', name='agreed_at',
                            field=models.DateTimeField(blank=True, null=True)),
        migrations.CreateModel(
            name='RideBid',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('amount_kobo', models.PositiveBigIntegerField()),
                ('status', models.CharField(choices=[('pending', 'Pending'), ('accepted', 'Accepted'),
                                                     ('declined', 'Declined by passenger'), ('expired', 'Expired'),
                                                     ('cancelled', 'Cancelled'), ('withdrawn', 'Withdrawn by driver'),
                                                     ('passed', 'Driver passed')],
                                            db_index=True, default='pending', max_length=12)),
                ('distance_m', models.PositiveIntegerField(blank=True, null=True)),
                ('eta_min', models.PositiveSmallIntegerField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('expires_at', models.DateTimeField(db_index=True)),
                ('responded_at', models.DateTimeField(blank=True, null=True)),
                ('driver', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,
                                             related_name='ride_bids', to=settings.AUTH_USER_MODEL)),
                ('ride', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                           related_name='bids', to='rides.ride')),
            ],
            options={'ordering': ('amount_kobo', 'created_at', 'id')},
        ),
        migrations.AddConstraint(model_name='ridebid', constraint=models.UniqueConstraint(
            condition=models.Q(status='pending'), fields=('ride', 'driver'),
            name='movego_one_pending_bid_per_driver')),
        migrations.AddConstraint(model_name='ridebid', constraint=models.CheckConstraint(
            condition=models.Q(amount_kobo__gt=0), name='movego_bid_amount_positive')),
    ]
