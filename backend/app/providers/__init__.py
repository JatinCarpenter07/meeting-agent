from app.providers.base import registry
from app.providers.inputs.text import TextInputAdapter
from app.providers.notify.email.provider import EmailProvider
from app.providers.tasks.todoist.provider import TodoistProvider

registry.register_input(TextInputAdapter())
registry.register_task(TodoistProvider())
registry.register_notify(EmailProvider())

__all__ = ["registry"]