"""AI services shared by the routers and the job handlers (one instance per app)."""

from dataclasses import dataclass

from app.ai.claude import Claude, ClientFactory
from app.ai.generate import SiteGenerator
from app.ai.translate import Translator
from app.core.config import Settings


@dataclass
class AiServices:
    claude: Claude
    translator: Translator
    generator: SiteGenerator

    @classmethod
    def create(
        cls, settings: Settings, client_factory: ClientFactory | None = None
    ) -> "AiServices":
        claude = Claude(settings, client_factory)
        return cls(claude=claude, translator=Translator(claude), generator=SiteGenerator(claude))
