from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('vault', '0001_initial')]

    operations = [
        migrations.CreateModel(
            name='FileActivity',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('event_id', models.UUIDField(unique=True)),
                ('kind', models.CharField(choices=[('uploaded', 'Uploaded'), ('downloaded', 'Downloaded')], max_length=16)),
                ('occurred_at', models.DateTimeField()),
                ('file', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='activity', to='vault.sharedfile')),
            ],
            options={'ordering': ['-occurred_at', '-pk']},
        ),
    ]
