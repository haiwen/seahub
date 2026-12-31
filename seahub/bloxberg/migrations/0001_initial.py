from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name='BloxbergCertificate',
            fields=[
                ('obj_id', models.AutoField(primary_key=True, serialize=False)),
                ('transaction_id', models.CharField(db_index=True, default='', max_length=255)),
                ('content_type', models.CharField(max_length=16)),
                ('content_name', models.CharField(max_length=255)),
                ('repo_id', models.CharField(db_index=True, max_length=37)),
                ('commit_id', models.CharField(max_length=41)),
                ('path', models.TextField()),
                ('created', models.DateTimeField(db_index=True)),
                ('updated', models.DateTimeField(auto_now=True, db_index=True)),
                ('lease_until', models.DateTimeField(blank=True, db_index=True, null=True)),
                ('attempts', models.PositiveSmallIntegerField(default=0)),
                ('owner', models.CharField(db_index=True, max_length=255)),
                ('checksum', models.CharField(db_index=True, default='', max_length=64)),
                ('md', models.TextField(default='{}')),
                ('md_json', models.TextField(default='')),
                ('pdf', models.TextField(blank=True, default=None, null=True)),
                ('status', models.CharField(default='IN_PROGRESS', max_length=30)),
                ('error_msg', models.TextField(blank=True, default=None, null=True)),
            ],
            options={'db_table': 'bloxberg_certificate'},
        ),
    ]
