"""Conversão entre segundos e o formato hh:mm:ss.mmm usado na interface."""


def format_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    return f"{hours:02d}:{minutes:02d}:{seconds % 60:06.3f}"


def parse_time(text: str) -> float:
    """Aceita 'ss', 'mm:ss' ou 'hh:mm:ss', com fração opcional. Lança ValueError."""
    text = text.strip().replace(",", ".")
    if not text:
        raise ValueError("tempo vazio")
    parts = text.split(":")
    if len(parts) > 3:
        raise ValueError(f"tempo inválido: {text}")
    total = 0.0
    for part in parts:
        total = total * 60 + float(part)
    if total < 0:
        raise ValueError(f"tempo inválido: {text}")
    return total
