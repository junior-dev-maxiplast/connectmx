from django.db import models
from django.contrib.auth.models import AbstractUser
# Create your models here.

class User(AbstractUser):

    userId = models.CharField(max_length=20, unique=True)
    nameUser = models.CharField(max_length=150, null=True)
    id_sm = models.CharField(max_length=50, blank=True, null=True)
    id_erp = models.CharField(max_length=50, blank=True, null=True)
    is_representative = models.BooleanField(default=False)
    representative_code = models.CharField(max_length=30, blank=True, null=True, db_index=True)
    # Empresa do grupo a que este usuario pertence hoje. E o padrao sugerido ao
    # abrir um chamado no portal (tiqueue.PortalDemand.company copia daqui na
    # abertura); mudar o usuario de empresa nao reescreve chamados antigos.
    company = models.ForeignKey(
        "tiqueue.PortalCompany",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="users",
    )
    is_system_admin = models.BooleanField(default=False)
    # Atendente da fila de TI. Separado de is_system_admin de proposito: quem
    # atende chamado nao precisa administrar o ConnectMX inteiro, e quem
    # administra o sistema nem sempre atende.
    is_support_attendant = models.BooleanField(default=False)
    # Contas exclusivas do Dashes entram com isto desmarcado: autenticam
    # normalmente, mas o middleware não as deixa abrir o ConnectMX interno.
    can_access_internal = models.BooleanField(default=True)
    last_access_at = models.DateTimeField(blank=True, null=True)
    last_data_change_at = models.DateTimeField(blank=True, null=True)
    # Teto diario de analises de IA no Dashes. Em branco = sem limite, que é o
    # comportamento que existia antes deste campo; 0 bloqueia todas.
    dashes_ai_daily_limit = models.PositiveIntegerField(blank=True, null=True)
    # Comitê Comercial: pode gravar as metas e os dados digitados (tela "Metas e dados" e botão "Preencher").
    # Sem isto, essas telas ficam só para leitura; o administrador do sistema sempre pode.
    can_edit_committee = models.BooleanField(default=False)
    email = models.EmailField(unique=True)

    USERNAME_FIELD = 'username'
    REQUIRED_FIELDS = ['userId', 'email']

    @property
    def can_edit_committee_data(self):
        """Pode alterar as metas e os dados digitados do Comitê Comercial (marcado no cadastro, ou administrador)."""
        return bool(self.can_edit_committee or self.is_system_admin or self.is_superuser)

    @property
    def is_support_staff(self):
        """Este usuário atende a fila de TI (atendente marcado ou admin)."""
        return bool(self.is_support_attendant or self.is_system_admin or self.is_superuser)

    @staticmethod
    def support_attendants():
        """Quem pode atender a fila de TI, na ordem em que aparece nas listas.

        Fica aqui para existir uma definição só: a mesma regra alimenta a
        checagem de permissão e o seletor de transferência, e quando estavam
        duplicadas o atendente aparecia na fila mas não na lista de destino.
        """
        return (
            User.objects.filter(is_active=True)
            .filter(
                models.Q(is_support_attendant=True)
                | models.Q(is_system_admin=True)
                | models.Q(is_superuser=True)
            )
            .order_by("nameUser", "username", "id")
        )


class DashesAiUsage(models.Model):
    """Quantas analises de IA o usuario pediu em cada dia.

    Uma linha por usuario/dia: o contador precisa ser persistente para o limite
    valer entre sessoes e maquinas, e guardar por dia deixa o historico de
    consumo disponivel sem custo extra.
    """

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="dashes_ai_usages",
    )
    usage_date = models.DateField(db_index=True)
    request_count = models.PositiveIntegerField(default=0)
    last_request_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-usage_date", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "usage_date"],
                name="unique_dashes_ai_usage_per_day",
            )
        ]

    def __str__(self):
        return f"{self.user} - {self.usage_date} - {self.request_count}"
