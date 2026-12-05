import os

# The suite's fixtures are the maintainers' own CC-BY work (module-scoped
# subprocess fixtures included); test_licence.py overrides per test.
os.environ["EXSCRIPTOR_LICENCE"] = "CC-BY-4.0"
