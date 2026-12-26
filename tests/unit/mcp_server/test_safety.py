"""Unit tests for the program static-safety gate (P1)."""

from __future__ import annotations

import pytest

from p2s.dsl.safety import inspect_source

GOOD = '''
from p2s.dsl import Program

p = Program("demo")
W = p.param("W", 0.10, bounds=(0.05, 0.2))

def add_board(link, width):
    link.box(size=(width, 0.1, 0.02), center=(0, 0, 0.01))

body = p.link("body")
add_board(body, W)
p.joint("slide", parent="body", child="body", type="prismatic", limits=(0.0, 0.1))
p.build()
'''


def test_fixture_style_program_is_allowed():
    result = inspect_source(GOOD)
    assert result["ok"], result["errors"]
    assert result["imports"] == ["p2s.dsl"]
    assert result["params"][0]["name"] == "W"
    assert result["params"][0]["value"] == 0.10
    assert result["params"][0]["bounds"] == (0.05, 0.2)
    assert result["links"] == ["body"]
    assert result["joints"] == ["slide"]


@pytest.mark.parametrize("snippet", [
    "import os\n",
    "import sys\n",
    "from subprocess import run\n",
    "open('/etc/passwd')\n",
    "__import__('os')\n",
    "eval('1+1')\n",
    "getattr(p, 'x')\n",
    "p.__class__\n",
    "class X:\n    pass\n",
    "try:\n    pass\nexcept Exception:\n    pass\n",
    "with open('x') as f:\n    pass\n",
    "lambda: 1\n",
])
def test_unsafe_syntax_is_rejected(snippet):
    result = inspect_source(snippet)
    assert result["ok"] is False
    assert result["errors"]


def test_syntax_error_is_reported_with_line():
    result = inspect_source("p = Program(\n")
    assert result["ok"] is False
    assert result["errors"][0]["line"] >= 1


def test_math_and_torch_are_allowed():
    # The authoring guide allows a function-local torch import for vectorized
    # profile generation (superellipse template); numpy is not allowed.
    result = inspect_source(
        "import math\n"
        "def profile(n):\n"
        "    import torch\n"
        "    t = torch.linspace(0, 6.283, n)\n"
        "    return t\n")
    assert result["ok"], result["errors"]
    assert "torch" in result["imports"]


def test_numpy_is_not_allowed():
    result = inspect_source("import numpy as np\n")
    assert result["ok"] is False


@pytest.mark.parametrize("snippet", [
    "import torch\ntorch.os.system('true')\n",
    "import torch as t\nt.os.system('true')\n",
    "import torch\nx = torch\nx.os.system('true')\n",
    "from torch import os\n",
    "from torch import hub\n",
    "from torch import subprocess\n",
    "import math\nmath.os\n",
    "import math\nmath.__loader__\n",
    "from p2s.dsl import os\n",
    "from p2s.dsl import *\n",
    "import p2s.dsl\np2s.dsl.spec.math.os\n",
    "import torch\ntorch.tensor([1]).__class__.__bases__\n",
])
def test_module_attribute_chains_cannot_escape_whitelist(snippet):
    result = inspect_source(snippet)
    assert result["ok"] is False, result
    assert result["errors"]


def test_allowed_math_torch_and_dsl_surface_still_passes():
    source = (
        "from p2s.dsl import Program\n"
        "import math\n"
        "import torch\n"
        "def profile(n):\n"
        "    t = torch.linspace(0, 6.283, n)\n"
        "    return torch.stack([torch.cos(t), torch.sin(t)])\n"
        "p = Program('demo')\n"
        "a = math.radians(90)\n"
        "body = p.link('body')\n"
        "body.box(size=(0.1, 0.1, 0.1), center=(0, 0, 0.05))\n"
        "p.build()\n"
    )
    result = inspect_source(source)
    assert result["ok"] is True, result["errors"]
