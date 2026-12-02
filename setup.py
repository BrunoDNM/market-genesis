"""Package the native engine; scientific application code stays in its repository."""

from pathlib import Path
import subprocess
import sys

from setuptools import Distribution, setup
from setuptools.command.build_py import build_py
from wheel.bdist_wheel import bdist_wheel


class BuildNative(build_py):
    def run(self):
        subprocess.run([sys.executable, str(Path(__file__).parent / "scripts/build_ocaml.py")], check=True)
        super().run()


class NativeDistribution(Distribution):
    def has_ext_modules(self):
        return True


class PlatformWheel(bdist_wheel):
    def get_tag(self):
        _, _, platform = super().get_tag()
        return "py3", "none", platform


setup(cmdclass={"build_py": BuildNative, "bdist_wheel": PlatformWheel}, distclass=NativeDistribution)
