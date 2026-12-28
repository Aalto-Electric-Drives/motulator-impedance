# ruff: noqa

# Configuration file for the Sphinx documentation builder. The configuration follows
# that of motulator, so that the documentation has the same style.
#
# For a full list of options, see the documentation:
# https://www.sphinx-doc.org/en/master/usage/configuration.html

# -- Path setup ------------------------------------------------------------------------

import os
import sys
from importlib.metadata import version as package_version

sys.path.insert(0, os.path.abspath("../.."))

os.environ["BUILDING_DOCS"] = "1"

# -- Project information ---------------------------------------------------------------

project = "motulator-impedance"
copyright = "2026, Aalto Electric Drives"
author = "Aalto Electric Drives"

# The full version, including alpha/beta/rc tags
release = package_version("motulator-impedance")

# -- General configuration -------------------------------------------------------------

extensions = [
    "sphinx.ext.intersphinx",
    "sphinx.ext.napoleon",
    "sphinx.ext.viewcode",
    "numpydoc",
    "sphinx_copybutton",
    "sphinx.ext.mathjax",
    "sphinx_gallery.gen_gallery",
    "sphinxcontrib.bibtex",
    "myst_parser",
]

bibtex_bibfiles = ["refs.bib"]
bibtex_default_style = "plain"
bibtex_reference_style = "author_year"

myst_enable_extensions = [
    "dollarmath",  # For $...$ and $$...$$ math
    "amsmath",  # For numbered equations
    "deflist",  # For definition lists
    "fieldlist",  # For field lists
    "html_admonition",  # For note/warning boxes
    "colon_fence",  # For ::: fenced blocks
    "attrs_inline",  # For inline attributes
    "substitution",  # For substitutions
]

source_suffix = {".rst": "restructuredtext", ".md": "markdown"}

# Links to the documentation of motulator, e.g., {class}`motulator.drive.model.SynchronousMachine`
intersphinx_mapping = {
    "python": ("https://docs.python.org/3", None),
    "matplotlib": ("https://matplotlib.org/stable", None),
    "motulator": ("https://aalto-electric-drives.github.io/motulator/", None),
}

extensions.append("autoapi.extension")
autoapi_type = "python"
autoapi_dirs = ["../../motulator_impedance"]
autodoc_typehints = "description"
autodoc_typehints_format = "short"
autoapi_options = [
    "members",
    "show-inheritance",
    "show-module-summary",
    "imported-members",
]
autoapi_template_dir = "../_templates/autoapi"
autoapi_python_class_content = "class"
autoapi_keep_files = True
autoapi_add_toctree_entry = False
autoapi_member_order = "alphabetical"

sphinx_gallery_conf = {
    "examples_dirs": ["../../examples"],
    "gallery_dirs": ["examples"],
    "subsection_order": ["../../examples/drive", "../../examples/grid"],
}

exclude_patterns = ["_build", "build", "Thumbs.db", ".DS_Store"]

# -- Options for HTML output -----------------------------------------------------------

html_theme = "sphinx_book_theme"
html_theme_options = {
    "repository_url": "https://github.com/Aalto-Electric-Drives/motulator-impedance",
    "use_repository_button": True,
    "navigation_with_keys": False,
}
