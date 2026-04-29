from setuptools import setup, find_packages
import os

pkg_name = "rbp_hrms_portal"
pkg_version = "0.0.1"

setup(
    name=pkg_name,
    version=pkg_version,
    description="Public SaaS portal for RBP HRMS",
    author="Remote Business Partner",
    author_email="support@remotebusinesspartner.com",
    packages=find_packages(include=[pkg_name, f"{pkg_name}.*"]),
    zip_safe=False,
    include_package_data=True,
    install_requires=[],
)
