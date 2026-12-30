from django.db import migrations


def mark_generated_demo_patients(apps, schema_editor):
    Patient = apps.get_model("records", "Patient")
    Patient.objects.using(schema_editor.connection.alias).filter(
        patient_number__startswith="DEMO-",
        notes__startswith="DEMO DATA ONLY.",
    ).update(is_demo=True)


class Migration(migrations.Migration):
    dependencies = [("records", "0004_patient_is_demo")]

    operations = [
        migrations.RunPython(mark_generated_demo_patients, migrations.RunPython.noop),
    ]
