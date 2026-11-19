from setuptools import setup, find_packages

setup(
    name="dnd_toolbox",
    version="0.1.0",
    author="Leonardo Cesconi",
    description="A modular DnD assistant with combat, loot, spellbook and API/frontend features.",
    packages=find_packages(where="src"),
    package_dir={"": "src"},
    include_package_data=True,
    install_requires=[
        "fastapi==0.115.12",
        "uvicorn==0.34.1",
        "streamlit==1.44.1",
        "requests==2.32.3",
        "python-dotenv==1.1.0",
        "opencv-python-headless==4.11.0.86",
    ],
    python_requires=">=3.10",
)
