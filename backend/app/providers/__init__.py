from app.providers.base import registry
from app.providers.inputs.text import TextInputAdapter

registry.register_input(TextInputAdapter())

__all__ = ["registry"]