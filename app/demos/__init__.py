from app.demos.assignment import build_assignment_ir, ASSIGNMENT_DEMO
from app.demos.rostering import build_rostering_ir, ROSTERING_DEMO

DEMOS = {
    ROSTERING_DEMO["id"]: ROSTERING_DEMO,
    ASSIGNMENT_DEMO["id"]: ASSIGNMENT_DEMO,
}

__all__ = [
    "DEMOS",
    "ASSIGNMENT_DEMO",
    "ROSTERING_DEMO",
    "build_assignment_ir",
    "build_rostering_ir",
]
