from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0062_public_score_labels"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="release_year_filter",
            field=models.CharField(
                blank=True,
                default="",
                help_text="Release year filter for movies and series. Empty means All.",
                max_length=32,
            ),
        ),
    ]
