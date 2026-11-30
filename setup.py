from setuptools import setup, find_packages

setup(
    name="frontierharness",
    version="0.1.0",
    packages=find_packages(),
    package_data={"frontierharness": ["py.typed"]},
    include_package_data=True,
)
