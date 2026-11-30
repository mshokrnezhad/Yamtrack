from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("app", "0071_goodreads_source"),
    ]

    operations = [
        migrations.AddField(
            model_name="item",
            name="release_date",
            field=models.DateField(blank=True, db_index=True, null=True),
        ),
    ]
