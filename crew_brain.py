"""Stub for crew_brain - crewai langchain dep conflict on Py3.14."""

class SyndicateCrew:
    def __init__(self):
        pass

    def run(self, topic, context):
        raise RuntimeError("crewai unavailable - using fallback")
