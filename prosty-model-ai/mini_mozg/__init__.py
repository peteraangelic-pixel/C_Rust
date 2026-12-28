"""MiniMózg — prosty model AI napisany od zera (stdlib only).

Składniki: klasyfikator intencji (naiwny Bayes), kalkulator (własny parser),
silnik logiki (sylogizm), pamięć trwała (JSON) i opcjonalny dostęp do
Wikipedii. Patrz ../README.md.
"""

from .czat import MiniMozg
from .model import NaiwnyBayes
from .siec import SiecIntencji

__all__ = ["MiniMozg", "NaiwnyBayes", "SiecIntencji"]
__version__ = "0.1.0"
