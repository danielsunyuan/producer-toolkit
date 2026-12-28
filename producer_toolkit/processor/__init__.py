"""
Processor module for Producer Toolkit.

Stem separation backends: Demucs (default) and optional DeFormer (12 stems).
"""

from .demucs_processor import extract_stems
from .deformer_processor import STEM_NAMES as DEFORMER_STEM_NAMES

__all__ = ["extract_stems", "DEFORMER_STEM_NAMES"]
