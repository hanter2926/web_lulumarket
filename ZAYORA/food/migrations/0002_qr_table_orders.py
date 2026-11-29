import uuid

from django.db import migrations, models
import django.db.models.deletion


def populate_qr_tokens(apps, schema_editor):
    restaurant_model = apps.get_model("food", "Restaurant")
    table_model = apps.get_model("food", "RestaurantTable")
    database = schema_editor.connection.alias

    for restaurant in restaurant_model.objects.using(database).filter(
        qr_token__isnull=True
    ).iterator():
        restaurant.qr_token = uuid.uuid4()
        restaurant.save(using=database, update_fields=["qr_token"])

    for table in table_model.objects.using(database).filter(
        qr_token__isnull=True
    ).iterator():
        table.qr_token = uuid.uuid4()
        table.save(using=database, update_fields=["qr_token"])


class Migration(migrations.Migration):

    dependencies = [
        ("food", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="restaurant",
            name="qr_token",
            field=models.UUIDField(
                editable=False,
                null=True,
            ),
        ),
        migrations.AddField(
            model_name="restauranttable",
            name="qr_token",
            field=models.UUIDField(
                editable=False,
                null=True,
            ),
        ),
        migrations.AddField(
            model_name="order",
            name="table",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="orders",
                to="food.restauranttable",
            ),
        ),
        migrations.AddField(
            model_name="order",
            name="idempotency_key",
            field=models.UUIDField(
                blank=True,
                editable=False,
                null=True,
                unique=True,
            ),
        ),
        migrations.RunPython(populate_qr_tokens, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="restaurant",
            name="qr_token",
            field=models.UUIDField(
                default=uuid.uuid4,
                editable=False,
                unique=True,
            ),
        ),
        migrations.AlterField(
            model_name="restauranttable",
            name="qr_token",
            field=models.UUIDField(
                default=uuid.uuid4,
                editable=False,
                unique=True,
            ),
        ),
    ]
