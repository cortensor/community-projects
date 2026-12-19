import importlib.metadata
import sys


def test_openminion_is_pinned_to_0_1_27():
    assert importlib.metadata.version("openminion") == "0.1.27"


def test_python_is_3_12():
    assert sys.version_info[:2] == (3, 12)


def test_outlast_version():
    import outlast

    assert outlast.__version__ == "0.1.0"
