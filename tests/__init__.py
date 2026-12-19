"""Tests use a throwaway data folder so they never touch your real database."""

import os
import tempfile

os.environ["BOTARMY_DATA_DIR"] = tempfile.mkdtemp(prefix="botarmy_test_")
