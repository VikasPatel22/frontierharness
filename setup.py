from setuptools import setup, find_packages

setup(
    name="agentharness",
    version="0.1.0",
    packages=find_packages(),
    package_data={"agentharness": ["py.typed"]},
    include_package_data=True,
)
