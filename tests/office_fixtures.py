"""Generated Open XML files containing synthetic visible and hidden content."""
from pathlib import Path

FIXTURES = Path(__file__).with_name('fixtures') / 'office'


def word():
    return (FIXTURES / 'plan.docx').read_bytes()


def excel():
    return (FIXTURES / 'cells.xlsx').read_bytes()


def powerpoint():
    return (FIXTURES / 'slides.pptx').read_bytes()
