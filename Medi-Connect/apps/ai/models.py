from django.conf import settings
from django.db import models


class AIConversation(models.Model):
    class Role(models.TextChoices):
        PROMPT = "prompt", "Prompt"
        RESPONSE = "response", "Response"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="ai_conversations",
    )
    role = models.CharField(max_length=20, choices=Role.choices)
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at",)
        indexes = [
            models.Index(fields=["user", "created_at"], name="ai_conv_user_created_idx"),
        ]

    def __str__(self):
        return f"{self.role} - {self.user} - {self.created_at:%Y-%m-%d %H:%M}"
