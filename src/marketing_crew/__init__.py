"""AI Marketing Crew — configurable brief validation, factual checking, and evaluation."""

from .brief import BriefValidationError, DEFAULT_BRIEF, load_brief, to_crew_inputs, validate_brief
from .evaluator import EVALUATION_DIMENSIONS, evaluate_outputs, format_evaluation_markdown
from .validator import REQUIRED_CALENDAR_FIELDS, validate_calendar, validate_strategy

__all__ = [
    "BriefValidationError",
    "DEFAULT_BRIEF",
    "EVALUATION_DIMENSIONS",
    "REQUIRED_CALENDAR_FIELDS",
    "evaluate_outputs",
    "format_evaluation_markdown",
    "load_brief",
    "to_crew_inputs",
    "validate_brief",
    "validate_calendar",
    "validate_strategy",
]
