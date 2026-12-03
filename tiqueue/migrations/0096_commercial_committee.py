"""Comitê Comercial: justificativas, ações e decisões e números digitados, e o painel "commercial-committee" no Dashes.

O painel recria a planilha "Comitê Comercial - Maxiplast" (9 indicadores mensais com status, justificativa e
ação, mais a lista de Ações e Decisões) com os números do ERP. O acesso começa pelos administradores.
"""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

DASHBOARD = {
    "slug": "commercial-committee",
    "name": "Comitê Comercial",
    "description": "Painel mensal do comitê: indicadores, justificativas, ações e decisões",
    "url_name": "dashesCommitteePanel",
    "display_order": 13,
    "icon_path": '<path d="M4 19h16"></path><path d="M6 15h3v4H6zM11 11h3v8h-3zM16 7h3v12h-3z"></path><path d="M4 7l4-3 4 3 4-3"></path>',
}


def seed(apps, schema_editor):
    Dashboard = apps.get_model("tiqueue", "Dashboard")
    DashboardAccess = apps.get_model("tiqueue", "DashboardAccess")
    User = apps.get_model("accounts", "User")
    dashboard, _ = Dashboard.objects.update_or_create(
        slug=DASHBOARD["slug"], defaults={key: value for key, value in DASHBOARD.items() if key != "slug"}
    )
    admins = (User.objects.filter(is_system_admin=True) | User.objects.filter(is_superuser=True)).distinct()
    for user in admins:
        DashboardAccess.objects.get_or_create(user=user, dashboard=dashboard)


def unseed(apps, schema_editor):
    apps.get_model("tiqueue", "Dashboard").objects.filter(slug=DASHBOARD["slug"]).delete()


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('tiqueue', '0095_sales_budget'),
    ]

    operations = [
        migrations.CreateModel(
            name='CommitteeNote',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('year', models.PositiveSmallIntegerField()),
                ('month', models.PositiveSmallIntegerField()),
                ('indicator', models.CharField(max_length=30)),
                ('text', models.TextField(blank=True)),
                ('action_number', models.PositiveIntegerField(blank=True, null=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('updated_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='committee_notes', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'ordering': ['-year', '-month', 'indicator'],
                'constraints': [models.UniqueConstraint(fields=('year', 'month', 'indicator'), name='uniq_committee_note')],
            },
        ),
        migrations.CreateModel(
            name='CommitteeAction',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('number', models.PositiveIntegerField(unique=True)),
                ('committee_date', models.DateField()),
                ('kind', models.CharField(choices=[('plano', 'Plano de ação'), ('decisao', 'Decisão da Diretoria')], default='plano', max_length=10)),
                ('origin', models.CharField(choices=[('indicador', 'Indicador do mês'), ('semanal', 'Revisão semanal'), ('comite', 'Comitê anterior')], default='indicador', max_length=10)),
                ('subject', models.CharField(max_length=160)),
                ('indicator', models.CharField(blank=True, max_length=30)),
                ('description', models.TextField()),
                ('responsible', models.CharField(max_length=120)),
                ('board', models.CharField(choices=[('comercial', 'Comercial'), ('operacoes', 'Operações'), ('industrial', 'Industrial'), ('financeira', 'Financeira'), ('administrativa', 'Administrativa'), ('juridica', 'Jurídica')], default='comercial', max_length=15)),
                ('deadline', models.DateField()),
                ('status', models.CharField(choices=[('aberto', 'Aberto'), ('andamento', 'Em andamento'), ('concluido', 'Concluído'), ('cancelado', 'Cancelado')], default='aberto', max_length=10)),
                ('result', models.TextField(blank=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('completed_at', models.DateTimeField(blank=True, null=True)),
                ('created_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='committee_actions_created', to=settings.AUTH_USER_MODEL)),
                ('updated_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='committee_actions_updated', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'ordering': ['-number'],
            },
        ),
        migrations.CreateModel(
            name='CommitteeValue',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('year', models.PositiveSmallIntegerField()),
                ('month', models.PositiveSmallIntegerField()),
                ('key', models.CharField(max_length=40)),
                ('value', models.DecimalField(decimal_places=4, max_digits=16)),
                ('note', models.CharField(blank=True, max_length=200)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('updated_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='committee_values', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'ordering': ['year', 'month', 'key'],
                'constraints': [models.UniqueConstraint(fields=('year', 'month', 'key'), name='uniq_committee_value')],
            },
        ),
        migrations.RunPython(seed, unseed),
    ]
