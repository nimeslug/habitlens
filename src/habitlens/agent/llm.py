"""Dil modeli bağlantısı.

Ajan, modelle sadece `ChatModel` arayüzü üzerinden konuşur. Böylece:
* Gerçek kullanımda yerel Ollama modeli (OllamaModel) çalışır.
* Testlerde önceden yazılmış cevaplar veren sahte bir model kullanılır;
  testler Ollama'ya, internete ve rastgeleliğe bağlı olmaz.
* İleride başka bir sağlayıcı eklemek için sadece yeni bir sınıf yazmak yeter.
"""

from dataclasses import dataclass, field
from typing import Protocol

from ollama import Client


@dataclass
class ToolCall:
    name: str
    arguments: dict


@dataclass
class Reply:
    content: str  # modelin yazdığı metin (araç çağırıyorsa boş olabilir)
    tool_calls: list[ToolCall] = field(default_factory=list)


class ChatModel(Protocol):
    def chat(self, messages: list[dict], tools: list[dict]) -> Reply: ...


class OllamaModel:
    """Bilgisayarda çalışan Ollama sunucusundaki bir model."""

    def __init__(self, host: str, model: str, think: bool = False, context: int = 16384):
        self.client = Client(host=host)
        self.model = model
        self.think = think  # "düşünme" modu: daha yavaş, bazen daha isabetli
        # Bağlam penceresi (token): talimat + araç tanımları + sonuçlar + cevap buna sığmalı.
        # Ollama'nın varsayılanı küçük (4096); aşılınca en eski mesajlar, yani talimatlar
        # sessizce kesilir ve cevaplar yarıda kalır.
        self.context = context

    def chat(self, messages: list[dict], tools: list[dict]) -> Reply:
        response = self.client.chat(
            model=self.model,
            messages=messages,
            tools=tools,
            think=self.think,
            options={"num_ctx": self.context},
        )
        message = response.message
        calls = [
            ToolCall(call.function.name, dict(call.function.arguments))
            for call in message.tool_calls or []
        ]
        return Reply(message.content or "", calls)
