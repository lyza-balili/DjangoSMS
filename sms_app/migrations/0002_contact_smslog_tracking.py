from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('sms_app', '0001_initial'),
    ]

    operations = [
        migrations.CreateModel(
            name='Contact',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=60)),
                ('phone', models.CharField(max_length=20, unique=True)),
                ('note', models.CharField(blank=True, max_length=100)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
            options={
                'ordering': ['name'],
            },
        ),
        migrations.AddField(
            model_name='smslog',
            name='batch_id',
            field=models.CharField(blank=True, max_length=64),
        ),
        migrations.AddField(
            model_name='smslog',
            name='delivery_status',
            field=models.CharField(blank=True, choices=[('PENDING', 'Waiting for phone'), ('SENT', 'Sent by phone'), ('DELIVERED', 'Delivered'), ('FAILED', 'Not delivered'), ('UNKNOWN', 'Unknown')], max_length=12),
        ),
        migrations.AddField(
            model_name='smslog',
            name='status_checked_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
