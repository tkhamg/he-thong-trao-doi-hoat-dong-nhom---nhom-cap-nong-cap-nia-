from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('collaboration', '0002_roomreadstate'),
        ('collaboration', '0002_tailieu_thaoluan'),
    ]

    operations = [
        # Stop tracking the legacy models without dropping their existing data tables.
        migrations.SeparateDatabaseAndState(
            database_operations=[],
            state_operations=[
                migrations.DeleteModel(name='GroupDocument'),
                migrations.DeleteModel(name='GroupMessage'),
            ],
        ),
    ]
