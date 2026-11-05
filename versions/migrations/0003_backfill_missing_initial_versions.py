# Repeat the idempotent backfill for databases that applied an empty 0002.

from django.db import migrations


def backfill_missing_initial_versions(apps, schema_editor):
    File = apps.get_model("files", "File")
    FileVersion = apps.get_model("versions", "FileVersion")
    database = schema_editor.connection.alias

    for stored_file in File.objects.using(database).iterator():
        FileVersion.objects.using(database).get_or_create(
            file_id=stored_file.pk,
            version_number=1,
            defaults={
                "size_bytes": stored_file.size_bytes,
                "sha256": stored_file.sha256,
                "created_at": stored_file.created_at,
            },
        )


class Migration(migrations.Migration):
    dependencies = [
        ("versions", "0002_initialize_existing_versions"),
    ]

    operations = [
        migrations.RunPython(
            backfill_missing_initial_versions,
            reverse_code=migrations.RunPython.noop,
        ),
    ]
